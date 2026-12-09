"""Gestão de Demandas — ponto de entrada.

Execute com:  python main.py
"""
import logging
import sys
import traceback
from tkinter import messagebox

import ttkbootstrap as ttk

import db
import models
import relatorios
import utils
from telas.cadastros import TelaCadastros, TelaConfig
from telas.dashboard import TelaDashboard
from telas.detalhe import DetalheDemanda
from telas.dialogos import DemandaDialog
from telas.kanban import TelaKanban
from telas.lista import TelaLista
from telas.whatsapp import ImportarWhatsAppDialog

TEMA_CLARO, TEMA_ESCURO = "flatly", "darkly"
REFRESH_MS = 60_000
TICK_MS = 3_000  # frequência da checagem "aberta há mais de N segundos"


class App:
    def __init__(self):
        utils.configurar_log(db.BASE_DIR)
        db.inicializar()
        tema = models.cfg_get("tema", TEMA_CLARO)
        self.root = ttk.Window(title="Gestão de Demandas", themename=tema if tema in (TEMA_CLARO, TEMA_ESCURO) else TEMA_CLARO,
                               size=(1300, 800), minsize=(1050, 640))
        self.root.report_callback_exception = self._erro_tk
        sys.excepthook = self._excepthook
        self.detalhes = {}

        barra = ttk.Frame(self.root, padding=(10, 8))
        barra.pack(fill="x")
        ttk.Label(barra, text="Gestão de Demandas", font=("Segoe UI", 15, "bold")).pack(side="left")
        linha_estado = ttk.Frame(self.root, padding=(10, 0, 10, 8))
        linha_estado.pack(fill="x")
        ttk.Label(linha_estado, text="Meu status:").pack(side="left", padx=(0, 6))
        self.cb_estado = ttk.Combobox(linha_estado, values=models.ESTADOS_ANALISTA, state="readonly", width=14)
        self.cb_estado.pack(side="left")
        self.cb_estado.bind("<<ComboboxSelected>>", lambda e: self.mudar_estado())
        self.aviso_estado = ttk.Label(linha_estado, text="", font=("Segoe UI", 9, "bold"))
        self.aviso_estado.pack(side="left", padx=8)
        ttk.Button(barra, text="Backup", bootstyle="success-outline", command=self.backup).pack(side="right")
        ttk.Button(barra, text="Atualizar (F5)", bootstyle="secondary-outline",
                   command=lambda: self.atualizar_tudo(forcar=True)).pack(side="right", padx=8)
        ttk.Button(barra, text="+ Nova demanda (Ctrl+N)", bootstyle="primary",
                   command=self.nova_demanda).pack(side="right")
        ttk.Button(barra, text="Importar do WhatsApp (Ctrl+W)", bootstyle="info-outline",
                   command=self.importar_whatsapp).pack(side="right", padx=8)

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self._sujas = set()
        self.lista = TelaLista(self.nb, self)
        self.kanban = TelaKanban(self.nb, self)
        self.dashboard = TelaDashboard(self.nb, self)
        self.cadastros = TelaCadastros(self.nb, self)
        self.config = TelaConfig(self.nb, self)
        for tela, nome in ((self.lista, "Demandas"), (self.kanban, "Quadro Kanban"),
                           (self.dashboard, "Métricas"), (self.cadastros, "Cadastros"),
                           (self.config, "Configurações")):
            self.nb.add(tela, text=f"  {nome}  ")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._aba_mudou())

        self.status = ttk.Label(self.root, text="Pronto.", bootstyle="secondary", padding=(10, 2))
        self.status.pack(fill="x")

        r = self.root
        for seq in ("<Control-n>", "<Control-N>"):
            r.bind_all(seq, self._atalho(self.nova_demanda))
        for seq in ("<Control-f>", "<Control-F>"):
            r.bind_all(seq, self._atalho(self.buscar))
        for seq in ("<Control-w>", "<Control-W>"):
            r.bind_all(seq, self._atalho(self.importar_whatsapp))
        r.bind_all("<F5>", self._atalho(lambda: self.atualizar_tudo(forcar=True)))
        r.protocol("WM_DELETE_WINDOW", self.sair)

        self._pendente = False
        self._mostrar_estado()
        self._verificar_auto()
        self.atualizar_tudo()
        self.root.after(REFRESH_MS, self._auto)
        self.root.after(TICK_MS, self._tick)

    def _ocupado(self) -> bool:
        """True se há diálogo modal ou lista suspensa de combobox aberta.

        Usa o Tcl direto: root.grab_current() do tkinter gera KeyError('popdown')
        quando a lista de um combobox está aberta.
        """
        return bool(str(self.root.tk.call("grab", "current")))

    # ------------------------------------------------------------- atalhos
    def _atalho(self, fn):
        def handler(_e=None):
            if not self._ocupado():  # ignora com diálogos modais abertos
                self.root.after_idle(fn)
            return "break"
        return handler

    def buscar(self):
        self.nb.select(self.lista)
        self.lista.focar_busca()

    # ------------------------------------------------------ meu status
    def mudar_estado(self):
        models.definir_estado_analista(self.cb_estado.get())
        self.cb_estado.selection_clear()
        self._mostrar_estado()
        self.atualizar_tudo()

    def _mostrar_estado(self):
        estado, desde = models.estado_analista()
        self.cb_estado.set(estado)
        hora = f" desde {desde:%d/%m %H:%M}" if desde else ""
        if estado in models.ESTADOS_RELOGIO_PARADO:
            self.aviso_estado.configure(text=f"⏸ Tempo parado{hora}", bootstyle="danger")
        elif estado == "Em pausa":
            self.aviso_estado.configure(text=f"Em pausa{hora}", bootstyle="warning")
        else:
            self.aviso_estado.configure(text="")

    # --------------------------------------------------------- atualização
    def atualizar_tudo(self, forcar=False):
        """Marca todas as telas como desatualizadas, mas só redesenha a que está visível."""
        self._sujas = {self.lista, self.kanban, self.dashboard, self.cadastros}
        self._atualizar_visivel()
        for did, win in list(self.detalhes.items()):
            try:
                if win.winfo_exists():
                    win.recarregar(forcar)
                else:
                    self.detalhes.pop(did, None)
            except Exception:
                logging.exception("Falha ao atualizar detalhe %s", did)
        self.status.configure(text=f"Atualizado às {utils.fmt_dt(utils.agora_str())[-5:]}.")

    def _aba_atual(self):
        return self.nb.nametowidget(self.nb.select())

    def _atualizar_visivel(self):
        tela = self._aba_atual()
        if tela not in self._sujas:
            return
        self._sujas.discard(tela)
        try:
            if tela is self.lista:
                self.lista.carregar_filtros()
                self.lista.refresh()
            elif tela is self.dashboard:
                self.dashboard.atualizar()
            else:
                tela.refresh()
        except Exception:
            logging.exception("Falha ao atualizar a tela")

    def _aba_mudou(self):
        self.root.after(10, self._atualizar_visivel)  # a aba aparece antes de ser atualizada

    def _verificar_auto(self):
        try:
            if models.processar_auto_analise():
                self._pendente = True
        except Exception:
            logging.exception("auto-análise")

    def _tick(self):
        try:
            self._verificar_auto()
            if self._pendente and not self._ocupado():
                self._pendente = False
                self.atualizar_tudo()
        finally:  # um erro não pode interromper o ciclo
            self.root.after(TICK_MS, self._tick)

    def _auto(self):
        """Mantém 'tempo decorrido' e alertas de prazo em dia."""
        try:
            if not self._ocupado():
                self._sujas |= {self.lista, self.kanban}
                self._atualizar_visivel()
        except Exception:
            logging.exception("auto-refresh")
        self.root.after(REFRESH_MS, self._auto)

    # --------------------------------------------------------------- ações
    def importar_whatsapp(self):
        imp = ImportarWhatsAppDialog(self.root)
        self.root.wait_window(imp)
        if imp.prefill:
            self.nova_demanda(imp.prefill)
        elif imp.marcadas:
            self.status.configure(text=f"{imp.marcadas} mensagem(ns) marcada(s) como já tratadas.")

    def nova_demanda(self, prefill=None):
        dlg = DemandaDialog(self.root, self, prefill=prefill)
        self.root.wait_window(dlg)
        if dlg.resultado:
            if prefill and prefill.get("mensagens"):
                models.marcar_importadas(prefill["mensagens"], dlg.resultado)
            self.atualizar_tudo()
            d = models.obter_demanda(dlg.resultado)
            self.status.configure(text=f"Demanda {d['numero']} criada.")

    def abrir_detalhe(self, did):
        win = self.detalhes.get(did)
        if win is not None and win.winfo_exists():
            win.deiconify()
            win.lift()
            win.focus_force()
            return
        self.detalhes[did] = DetalheDemanda(self.root, self, did)

    def backup(self):
        try:
            destino = relatorios.criar_backup()
        except Exception as e:
            logging.exception("backup")
            messagebox.showerror("Backup", f"Não foi possível criar o backup.\n\n{e}", parent=self.root)
            return
        self.status.configure(text=f"Backup criado: {destino.name}")
        if messagebox.askyesno("Backup concluído", f"Backup criado com sucesso:\n{destino}\n\nAbrir a pasta?",
                               parent=self.root):
            utils.abrir_arquivo(destino.parent)

    def tema_escuro(self):
        return ttk.Style().theme.type == "dark"

    def alternar_tema(self, escuro):
        nome = TEMA_ESCURO if escuro else TEMA_CLARO
        ttk.Style().theme_use(nome)
        models.cfg_set("tema", nome)
        for tela in (self.lista, self.kanban, self.dashboard, self.config):
            try:
                tela.retema()
            except Exception:
                logging.exception("retema")
        ttk.Style().configure("Treeview", rowheight=26)
        self.atualizar_tudo()

    # ---------------------------------------------------------------- erros
    def _erro_tk(self, exc, val, tb):
        logging.error("Erro na interface", exc_info=(exc, val, tb))
        try:
            messagebox.showerror(
                "Erro inesperado", f"Ocorreu um erro, mas o programa continua aberto.\n\n{val}\n\n"
                f"Detalhes registrados em {db.BASE_DIR / 'erros.log'}", parent=self.root)
        except Exception:
            traceback.print_exception(exc, val, tb)

    def _excepthook(self, exc, val, tb):
        logging.error("Erro não tratado", exc_info=(exc, val, tb))
        traceback.print_exception(exc, val, tb)

    def sair(self):
        try:
            db.fechar()
        finally:
            self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
