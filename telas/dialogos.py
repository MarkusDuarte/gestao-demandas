"""Diálogos: solicitante, nova/edição de demanda, resolução e nota interna."""
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

import ttkbootstrap as ttk

import checklist
import db
import models
from utils import fmt_dt, agora_str
from telas.widgets import (Dialogo, ImagePicker, SearchSelect, aviso_validacao, criar_texto)


def _rodape(dlg, texto_ok, comando, bootstyle="primary"):
    f = ttk.Frame(dlg, padding=(14, 8))
    f.pack(side="bottom", fill="x")
    ttk.Button(f, text=texto_ok, bootstyle=bootstyle, command=comando).pack(side="right")
    ttk.Button(f, text="Cancelar", bootstyle="secondary-outline", command=dlg.destroy).pack(side="right", padx=8)
    return f


# ------------------------------------------------------------ solicitante
class SolicitanteDialog(Dialogo):
    def __init__(self, master, solicitante=None, nome_inicial=""):
        super().__init__(master, "Editar solicitante" if solicitante else "Novo solicitante", 460, 330,
                         redimensionavel=False)
        self.sol = solicitante
        self.resultado = None
        s = solicitante or {"nome": nome_inicial}
        self.v = {k: tk.StringVar(value=s.get(k, "")) for k in ("nome", "setor", "email", "telefone")}
        self.ativo = tk.BooleanVar(value=bool(s.get("ativo", 1)))
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        campos = [("Nome *", "nome"), ("Setor / Filial", "setor"), ("E-mail", "email"), ("Telefone", "telefone")]
        self.entradas = {}
        for i, (rot, k) in enumerate(campos):
            ttk.Label(corpo, text=rot).grid(row=i, column=0, sticky="w", pady=5)
            e = ttk.Entry(corpo, textvariable=self.v[k])
            e.grid(row=i, column=1, sticky="ew", pady=5, padx=(10, 0))
            self.entradas[k] = e
        ttk.Checkbutton(corpo, text="Ativo", variable=self.ativo, bootstyle="round-toggle").grid(
            row=4, column=1, sticky="w", pady=8, padx=(10, 0))
        _rodape(self, "Salvar", self.salvar)
        self.bind("<Return>", lambda e: self.salvar())
        self.entradas["nome"].focus_set()

    def salvar(self):
        try:
            self.resultado = models.salvar_solicitante(
                self.sol["id"] if self.sol else None, self.v["nome"].get(), self.v["setor"].get(),
                self.v["email"].get(), self.v["telefone"].get(), self.ativo.get())
        except models.ErroValidacao as e:
            aviso_validacao(self, str(e), "Verifique os dados")
            return
        self.destroy()


# ---------------------------------------------------------------- demanda
class DemandaDialog(Dialogo):
    def __init__(self, master, app, demanda=None, prefill=None, pai=None):
        titulo_janela = (f"Editar demanda {demanda['numero']}" if demanda else
                         f"Nova subdemanda de {pai['numero']}" if pai else "Nova demanda")
        super().__init__(master, titulo_janela, 780, 730)
        self.pai = pai
        self.app, self.demanda, self.resultado = app, demanda, None
        corpo = ttk.Frame(self, padding=(14, 12, 14, 0))
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        corpo.rowconfigure(6, weight=1)

        numero = demanda["numero"] if demanda else f"{db.proximo_numero()}  (gerado ao salvar)"
        ttk.Label(corpo, text="Número").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Label(corpo, text=numero, font=("Segoe UI", 10, "bold")).grid(row=0, column=1, sticky="w", padx=10)
        ttk.Label(corpo, text="Abertura").grid(row=1, column=0, sticky="w", pady=4)
        la = ttk.Frame(corpo)
        la.grid(row=1, column=1, sticky="w", padx=10)
        self.abertura = tk.StringVar(value=fmt_dt(demanda["aberta_em"]) if demanda else "")
        ttk.Entry(la, textvariable=self.abertura, width=18, justify="center").pack(side="left")
        ttk.Label(la, text="dd/mm/aaaa hh:mm" + ("" if demanda else "  (vazio = agora)"),
                  bootstyle="secondary").pack(side="left", padx=8)

        ttk.Label(corpo, text="Título *").grid(row=2, column=0, sticky="w", pady=5)
        self.titulo = tk.StringVar(value=demanda["titulo"] if demanda else "")
        self.e_titulo = ttk.Entry(corpo, textvariable=self.titulo)
        self.e_titulo.grid(row=2, column=1, sticky="ew", padx=10)

        ttk.Label(corpo, text="Solicitante *").grid(row=3, column=0, sticky="w", pady=5)
        linha = ttk.Frame(corpo)
        linha.grid(row=3, column=1, sticky="ew", padx=10)
        linha.columnconfigure(0, weight=1)
        self.sel = SearchSelect(linha)
        self.sel.grid(row=0, column=0, sticky="ew")
        ttk.Button(linha, text="+ Novo solicitante", bootstyle="success-outline",
                   command=self.novo_solicitante).grid(row=0, column=1, padx=(8, 0))
        self._carregar_solicitantes(demanda["solicitante_id"] if demanda else None)

        ttk.Label(corpo, text="Categoria / Prioridade").grid(row=4, column=0, sticky="w", pady=5)
        l2 = ttk.Frame(corpo)
        l2.grid(row=4, column=1, sticky="w", padx=10)
        self.cats = models.listar_categorias(apenas_ativas=True)
        if demanda and demanda["categoria_id"] and demanda["categoria_id"] not in [c["id"] for c in self.cats]:
            self.cats += [c for c in models.listar_categorias() if c["id"] == demanda["categoria_id"]]
        nomes = ["(sem categoria)"] + [c["nome"] for c in self.cats]
        self.cat = ttk.Combobox(l2, values=nomes, state="readonly", width=26)
        self.cat.pack(side="left")
        atual = demanda["categoria"] if demanda and demanda["categoria_id"] else "(sem categoria)"
        self.cat.set(atual if atual in nomes else "(sem categoria)")
        ttk.Label(l2, text="Prioridade *").pack(side="left", padx=(16, 6))
        self.prio = ttk.Combobox(l2, values=models.PRIORIDADES, state="readonly", width=12)
        self.prio.set(demanda["prioridade"] if demanda else "Média")
        self.prio.pack(side="left")

        ttk.Label(corpo, text="Motivo / descrição *").grid(row=5, column=0, sticky="nw", pady=5)
        area = ttk.Frame(corpo)
        area.grid(row=5, column=1, rowspan=2, sticky="nsew", padx=10, pady=(5, 8))
        barra_chk = ttk.Frame(area)
        barra_chk.pack(fill="x", pady=(0, 4))
        ttk.Button(barra_chk, text="☐ Item de checklist", bootstyle="info-outline", takefocus=False,
                   command=self.inserir_checklist).pack(side="left")
        ttk.Label(barra_chk, text="selecione várias linhas para transformar todas em itens",
                  bootstyle="secondary").pack(side="left", padx=8)
        f, self.txt = criar_texto(area, 9)
        f.pack(fill="both", expand=True)
        self.txt.bind("<Return>", self._enter_checklist)
        if demanda:
            self.txt.insert("1.0", demanda["descricao"])
        corpo.rowconfigure(5, weight=1)

        if not demanda:
            self.picker = ImagePicker(self, "Imagens da abertura (opcional)")
            self.picker.pack(fill="x", padx=14, pady=(0, 4))
        else:
            self.picker = None
        _rodape(self, "Salvar alterações" if demanda else "Criar demanda", self.salvar)
        self.bind("<Control-Return>", lambda e: self.salvar())
        if pai and not demanda:  # a subdemanda herda solicitante, categoria e prioridade da principal
            prefill = {"solicitante_id": pai["solicitante_id"], "categoria_id": pai["categoria_id"],
                       "prioridade": pai["prioridade"]}
        if prefill:
            self._aplicar_prefill(prefill)
        self.e_titulo.focus_set()

    # ------------------------------------------------------------ checklist
    def inserir_checklist(self):
        t = self.txt
        try:
            primeira = int(t.index("sel.first").split(".")[0])
            ultima = int(t.index("sel.last - 1c").split(".")[0])
        except tk.TclError:
            primeira = ultima = int(t.index("insert").split(".")[0])
        for n in range(primeira, ultima + 1):
            linha = t.get(f"{n}.0", f"{n}.end")
            if checklist.ler_linha(linha) is not None:
                continue
            if primeira == ultima and linha.strip().endswith(":"):  # "Incluir nos roteiros:" -> item abaixo
                t.insert(f"{n}.end", f"\n{checklist.PENDENTE} ")
                t.mark_set("insert", f"{n + 1}.end")
            elif linha.strip() or primeira == ultima:
                t.insert(f"{n}.0", f"{checklist.PENDENTE} ")
                if primeira == ultima:
                    t.mark_set("insert", f"{n}.end")
        t.focus_set()

    def _enter_checklist(self, ev):
        """Enter em um item cria o próximo; Enter em item vazio encerra a lista."""
        if ev.state & 0x4:  # Ctrl+Enter continua salvando
            return None
        n = int(self.txt.index("insert").split(".")[0])
        item = checklist.ler_linha(self.txt.get(f"{n}.0", f"{n}.end"))
        if item is None:
            return None
        if not item[1]:
            self.txt.delete(f"{n}.0", f"{n}.end")
        else:
            self.txt.insert("insert", f"\n{checklist.PENDENTE} ")
            self.txt.see("insert")
        return "break"

    def _aplicar_prefill(self, p):
        self.titulo.set(p.get("titulo", ""))
        self.txt.insert("1.0", p.get("descricao", ""))
        if p.get("solicitante_id"):
            self.sel.set_id(p["solicitante_id"])
        elif p.get("autor"):
            self.sel.var.set(p["autor"])  # sugere o nome; use "+ Novo solicitante" se ainda não existir
        if p.get("categoria_id"):
            nome = next((c["nome"] for c in self.cats if c["id"] == p["categoria_id"]), None)
            if nome:
                self.cat.set(nome)
        if p.get("prioridade"):
            self.prio.set(p["prioridade"])
        if p.get("aberta_em"):
            self.abertura.set(p["aberta_em"].strftime("%d/%m/%Y %H:%M"))
        if p.get("imagens") and self.picker:
            self.picker._adicionar_arquivos(p["imagens"])

    def _carregar_solicitantes(self, selecionar=None):
        lista = models.listar_solicitantes(apenas_ativos=True)
        if selecionar and selecionar not in [s["id"] for s in lista]:
            extra = models.obter_solicitante(selecionar)
            if extra:
                lista.append(extra)
        self.sel.set_items([(s["id"], models.rotulo_solicitante(s)) for s in lista])
        if selecionar:
            self.sel.set_id(selecionar)

    def novo_solicitante(self):
        dlg = SolicitanteDialog(self, nome_inicial="" if self.sel.sel_id else self.sel.var.get().strip())
        self.wait_window(dlg)
        if dlg.resultado:
            self._carregar_solicitantes(dlg.resultado)
            self.app.atualizar_tudo()
        self.sel.focus_entry()

    def salvar(self):
        erros, foco = [], None
        titulo = self.titulo.get().strip()
        sid = self.sel.get_id()
        desc = self.txt.get("1.0", "end").strip()
        if not titulo:
            erros.append("Informe o título da demanda."); foco = foco or self.e_titulo
        if not sid:
            erros.append("Selecione um solicitante da lista (ou cadastre um novo em \"+ Novo solicitante\").")
            foco = foco or self.sel.entry
        if not self.prio.get():
            erros.append("Selecione a prioridade.")
        if not desc:
            erros.append("Informe o motivo/descrição detalhada."); foco = foco or self.txt
        if erros:
            aviso_validacao(self, "Corrija os itens abaixo:\n\n" + "\n".join("• " + e for e in erros))
            if foco:
                foco.focus_set()
            return
        abertura = None
        txt_ab = self.abertura.get().strip()
        if txt_ab:
            try:
                abertura = datetime.strptime(txt_ab, "%d/%m/%Y %H:%M")
            except ValueError:
                aviso_validacao(self, "A data/hora de abertura deve estar no formato dd/mm/aaaa hh:mm.")
                return
        elif self.demanda:
            aviso_validacao(self, "Informe a data/hora de abertura.")
            return
        nome_cat = self.cat.get()
        cid = next((c["id"] for c in self.cats if c["nome"] == nome_cat), None)
        try:
            if self.demanda:
                models.atualizar_demanda(self.demanda["id"], titulo, sid, cid, self.prio.get(), desc, abertura)
                self.resultado = self.demanda["id"]
            else:
                self.resultado = models.criar_demanda(titulo, sid, cid, self.prio.get(), desc,
                                                      self.picker.get_items(), abertura,
                                                      self.pai["id"] if self.pai else None)
        except models.ErroValidacao as e:
            aviso_validacao(self, str(e))
            return
        except Exception as e:
            messagebox.showerror("Erro ao salvar", f"Não foi possível salvar a demanda.\n\n{e}", parent=self)
            raise
        self.destroy()


# --------------------------------------------------------------- resolução
class ResolucaoDialog(Dialogo):
    """Tela obrigatória ao concluir uma demanda."""

    def __init__(self, master, demanda):
        super().__init__(master, f"Resolução — {demanda['numero']}", 760, 700)
        self.demanda, self.ok = demanda, False
        corpo = ttk.Frame(self, padding=(14, 12, 14, 0))
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(3, weight=1)
        ttk.Label(corpo, text=f"{demanda['numero']} — {demanda['titulo']}",
                  font=("Segoe UI", 11, "bold"), wraplength=700).grid(row=0, column=0, sticky="w")
        ttk.Label(corpo, text="A data/hora de conclusão será registrada automaticamente ao confirmar.",
                  bootstyle="secondary").grid(row=1, column=0, sticky="w", pady=(2, 8))
        ttk.Label(corpo, text="Descrição da solução *").grid(row=2, column=0, sticky="w")
        f, self.txt = criar_texto(corpo, 9)
        f.grid(row=3, column=0, sticky="nsew", pady=(2, 8))
        ttk.Label(corpo, text="Causa raiz (opcional — ajuda a identificar problemas recorrentes)").grid(
            row=4, column=0, sticky="w")
        self.causa = ttk.Combobox(corpo, values=models.causas_existentes())
        self.causa.grid(row=5, column=0, sticky="ew", pady=(2, 8))
        self.picker = ImagePicker(self, "Imagens da resolução (opcional)")
        self.picker.pack(fill="x", padx=14, pady=(0, 4))
        _rodape(self, "Concluir demanda", self.salvar, "success")
        self.bind("<Control-Return>", lambda e: self.salvar())
        self.txt.focus_set()

    def salvar(self):
        sol = self.txt.get("1.0", "end").strip()
        if not sol:
            aviso_validacao(self, "Informe a descrição da solução para concluir a demanda.")
            self.txt.focus_set()
            return
        try:
            models.concluir(self.demanda["id"], sol, self.causa.get(), self.picker.get_items())
        except models.ErroValidacao as e:
            aviso_validacao(self, str(e))
            return
        except Exception as e:
            messagebox.showerror("Erro ao concluir", f"Não foi possível concluir a demanda.\n\n{e}", parent=self)
            raise
        self.ok = True
        self.destroy()


# -------------------------------------------------------------------- nota
class NotaDialog(Dialogo):
    def __init__(self, master, demanda):
        super().__init__(master, f"Nova nota — {demanda['numero']}", 640, 520)
        self.demanda, self.ok = demanda, False
        corpo = ttk.Frame(self, padding=(14, 12, 14, 0))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Nota interna (fora do PDF, a menos que você escolha incluir). Em demanda atrasada, a nota conta como "
                       "progresso e estende o prazo.", wraplength=580, bootstyle="secondary").pack(anchor="w")
        f, self.txt = criar_texto(corpo, 8)
        f.pack(fill="both", expand=True, pady=(4, 8))
        self.picker = ImagePicker(self, "Imagem da nota (opcional)")
        self.picker.pack(fill="x", padx=14, pady=(0, 4))
        _rodape(self, "Adicionar nota", self.salvar)
        self.bind("<Control-Return>", lambda e: self.salvar())
        self.txt.focus_set()

    def salvar(self):
        try:
            models.comentar(self.demanda["id"], self.txt.get("1.0", "end"), self.picker.get_items())
        except models.ErroValidacao as e:
            aviso_validacao(self, str(e))
            return
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível salvar a nota.\n\n{e}", parent=self)
            raise
        self.ok = True
        self.destroy()


# ------------------------------------------------------------------ ações
def alterar_status(parent, app, demanda_id, novo) -> bool:
    """Muda o status; ao concluir abre a tela de Resolução (obrigatória). True se mudou."""
    try:
        d = models.obter_demanda(demanda_id)
    except models.ErroValidacao as e:
        messagebox.showwarning("Demanda", str(e), parent=parent)
        app.atualizar_tudo()
        return False
    if d["status"] == novo:
        return False
    if novo == "Concluído":
        pend = models.subdemandas_pendentes(demanda_id)
        if pend:
            messagebox.showwarning("Subdemandas pendentes", models._msg_pendentes(pend), parent=parent)
            return False
        feitos, total = checklist.progresso(d["descricao"])
        if feitos < total and not messagebox.askyesno(
                "Checklist incompleto", f"Faltam {total - feitos} de {total} itens do checklist.\n\n"
                "Concluir mesmo assim?", default="no", parent=parent):
            return False
        dlg = ResolucaoDialog(parent, d)
        parent.wait_window(dlg)
        mudou = dlg.ok
    else:
        if d["status"] == "Concluído" and not messagebox.askyesno(
                "Reabrir demanda", f"Reabrir a demanda {d['numero']} (voltar para \"{novo}\")?", parent=parent):
            return False
        try:
            models.mudar_status(demanda_id, novo)
            mudou = True
        except models.ErroValidacao as e:
            messagebox.showwarning("Status", str(e), parent=parent)
            return False
    if mudou:
        app.atualizar_tudo()
    return mudou
