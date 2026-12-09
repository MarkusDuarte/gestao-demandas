"""Janela de detalhe de uma demanda: dados, imagens, linha do tempo e ações."""
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk

import checklist
import models
import relatorios
from utils import abrir_arquivo, fmt_dt, fmt_dur
from telas.dialogos import DemandaDialog, NotaDialog, alterar_status
from telas.widgets import (COR_PRIORIDADE, COR_SLA, COR_STATUS, FONTE, Miniaturas, ScrollFrame,
                           TextoLeitura, cores)


def _selo(parent, texto, cor):
    return tk.Label(parent, text=f" {texto} ", bg=cor, fg="#ffffff", font=(FONTE, 9, "bold"), padx=4, pady=2)


class DetalheDemanda(tk.Toplevel):
    def __init__(self, master, app, demanda_id):
        super().__init__(master)
        self.app, self.did = app, demanda_id
        self.configure(bg=cores().bg)
        self.geometry("940x780")
        self.minsize(720, 520)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<F5>", lambda e: self.recarregar(forcar=True))
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.topo = ttk.Frame(self, padding=(14, 10, 14, 4))
        self.topo.pack(fill="x")
        self.botoes = ttk.Frame(self, padding=(14, 0, 14, 8))
        self.botoes.pack(fill="x")
        self.corpo = ScrollFrame(self)
        self.corpo.pack(fill="both", expand=True, padx=(14, 4), pady=(0, 10))
        self._assinatura = None
        self.recarregar()

    # ---------------------------------------------------------------- dados
    def recarregar(self, forcar=False):
        try:
            d = models.obter_demanda(self.did)
        except models.ErroValidacao:
            self.destroy()
            return
        self.d = d
        info = models.sla_info(d)
        ev = models.resumo_eventos(self.did)
        subs = tuple((s["id"], s["titulo"], s["status"], s["prioridade"]) for s in models.subdemandas_da(self.did))
        assinatura = (tuple((k, v) for k, v in d.items() if not k.endswith("_dt")), ev, subs,
                      info["estado"], info["prazo"].replace(second=0, microsecond=0), cores().bg)
        if not forcar and assinatura == self._assinatura:
            return
        self._assinatura = assinatura
        self.configure(bg=cores().bg)
        self.corpo.retema()
        posicao = self.corpo.canvas.yview()[0]
        self.after_idle(lambda: self.after(30, lambda: self.corpo.canvas.yview_moveto(posicao)))
        self.title(f"{d['numero']} — {d['titulo']}")
        self._montar_topo(d)
        self._montar_botoes(d)
        self._montar_corpo(d)

    def _limpar(self, w):
        for c in w.winfo_children():
            c.destroy()

    # ---------------------------------------------------------------- topo
    def _montar_topo(self, d):
        self._limpar(self.topo)
        c = cores()
        l1 = ttk.Frame(self.topo)
        l1.pack(fill="x")
        ttk.Label(l1, text=d["numero"], font=(FONTE, 11, "bold"), bootstyle="secondary").pack(side="left")
        _selo(l1, d["status"], COR_STATUS[d["status"]]).pack(side="left", padx=(10, 4))
        _selo(l1, f"Prioridade {d['prioridade']}", COR_PRIORIDADE[d["prioridade"]]).pack(side="left", padx=4)
        info = models.sla_info(d)
        _selo(l1, f"Prazo: {info['texto']}", COR_SLA[info["estado"]]).pack(side="left", padx=4)
        if d["pai_id"]:
            lp = ttk.Frame(self.topo)
            lp.pack(fill="x", pady=(4, 0))
            ttk.Label(lp, text="↳ Subdemanda de", bootstyle="secondary").pack(side="left")
            ttk.Button(lp, text=d["pai_numero"], bootstyle="link", padding=(4, 0),
                       command=lambda: self.app.abrir_detalhe(d["pai_id"])).pack(side="left")
        tk.Label(self.topo, text=d["titulo"], font=(FONTE, 15, "bold"), bg=c.bg, fg=c.fg, anchor="w",
                 justify="left", wraplength=860).pack(fill="x", pady=(6, 0))

    def _montar_botoes(self, d):
        self._limpar(self.botoes)
        b = self.botoes
        if d["status"] == "Aberto":
            ttk.Button(b, text="Iniciar análise", bootstyle="warning",
                       command=lambda: self._status("Em análise")).pack(side="left", padx=(0, 6))
        pend = models.subdemandas_pendentes(self.did)
        if d["status"] != "Concluído":
            ttk.Button(b, text="Concluir…", bootstyle="success", state="disabled" if pend else "normal",
                       command=lambda: self._status("Concluído")).pack(side="left", padx=(0, 6))
            ttk.Button(b, text="+ Subdemanda", bootstyle="info-outline",
                       command=self.nova_sub).pack(side="left", padx=(0, 6))
        else:
            ttk.Button(b, text="Reabrir", bootstyle="info",
                       command=lambda: self._status("Aberto")).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Adicionar nota", bootstyle="secondary",
                   command=self.nota).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Editar", bootstyle="secondary-outline",
                   command=self.editar).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Gerar PDF", bootstyle="primary-outline",
                   command=self.pdf).pack(side="left", padx=(0, 6))
        ttk.Button(b, text="Excluir", bootstyle="danger-outline",
                   command=self.excluir).pack(side="right")
        if pend and d["status"] != "Concluído":
            ttk.Label(b, text=f"⏳ {len(pend)} subdemanda(s) pendente(s)",
                      bootstyle="warning").pack(side="right", padx=10)

    # --------------------------------------------------------------- corpo
    def _secao(self, titulo):
        ttk.Label(self.corpo.inner, text=titulo, font=(FONTE, 11, "bold"), bootstyle="primary").pack(
            anchor="w", pady=(14, 4))

    def _montar_corpo(self, d):
        self.corpo.limpar()
        inner = self.corpo.inner
        agora = datetime.now()
        info = models.sla_info(d)

        grade = ttk.Frame(inner)
        grade.pack(fill="x", pady=(4, 0))
        grade.columnconfigure(1, weight=1)
        grade.columnconfigure(3, weight=1)
        dados = [
            ("Solicitante", d["solicitante"]), ("Setor / Filial", d["setor"] or "—"),
            ("E-mail", d["email"] or "—"), ("Telefone", d["telefone"] or "—"),
            ("Categoria", d["categoria"]), ("Prioridade", d["prioridade"]),
            ("Abertura", fmt_dt(d["aberta_em"])), ("Início da análise", fmt_dt(d["analise_em"])),
            ("Conclusão", fmt_dt(d["concluida_em"])),
            ("Tempo " + ("total" if d["concluida_dt"] else "decorrido"),
             fmt_dur(models.tempo_decorrido(d, agora))),
            ("Prazo limite (SLA" + (", estendido)" if d["prazo_dt"] and d["prazo_dt"] > d["aberta_dt"] and info["prazo"] == d["prazo_dt"] else ")"), info["prazo"].strftime("%d/%m/%Y %H:%M")), ("Situação do prazo", info["texto"]),
        ]
        for i, (k, v) in enumerate(dados):
            r, col = divmod(i, 2)
            ttk.Label(grade, text=k + ":", bootstyle="secondary").grid(row=r, column=col * 2, sticky="w",
                                                                      pady=2, padx=(0, 6))
            ttk.Label(grade, text=v, font=(FONTE, 10, "bold")).grid(row=r, column=col * 2 + 1, sticky="w",
                                                                    padx=(0, 20))

        feitos, total = checklist.progresso(d["descricao"])
        self._secao(f"Descrição  —  checklist {feitos}/{total}" if total else "Descrição")
        if total:
            ttk.Progressbar(inner, maximum=total, value=feitos, bootstyle="success").pack(fill="x", pady=(0, 6))
        self._descricao(inner, d)

        eventos = models.eventos_da_demanda(self.did)
        abertura = next((e for e in eventos if e["tipo"] == "abertura"), None)
        if abertura and abertura["imagens"]:
            self._secao("Imagens da abertura")
            Miniaturas(inner, abertura["imagens"]).pack(anchor="w")

        subs = models.subdemandas_da(self.did)
        if subs:
            feitas = sum(s["status"] == "Concluído" for s in subs)
            self._secao(f"Subdemandas ({feitas} de {len(subs)} concluídas)")
            ttk.Progressbar(inner, maximum=len(subs), value=feitas, bootstyle="success").pack(fill="x", pady=(0, 6))
            for s in subs:
                lin = ttk.Frame(inner)
                lin.pack(fill="x", pady=1)
                _selo(lin, s["status"], COR_STATUS[s["status"]]).pack(side="left")
                ttk.Button(lin, text=f"{s['numero']} — {s['titulo']}", bootstyle="link",
                           command=lambda i=s["id"]: self.app.abrir_detalhe(i)).pack(side="left", padx=6)
                ttk.Label(lin, text=f"{s['prioridade']}  •  {models.sla_info(s)['texto']}",
                          bootstyle="secondary").pack(side="right")

        if d["status"] == "Concluído":
            self._secao("Resolução")
            TextoLeitura(inner, d["solucao"] or "").pack(fill="x")
            if d["causa_raiz"]:
                ttk.Label(inner, text=f"Causa raiz: {d['causa_raiz']}", font=(FONTE, 10, "bold")).pack(
                    anchor="w", pady=(4, 0))

        self._secao("Linha do tempo")
        self._timeline(inner, eventos, d)

    def _descricao(self, inner, d):
        """Texto normal + itens de checklist clicáveis."""
        estado = "disabled" if d["status"] == "Concluído" else "normal"
        for bloco in checklist.blocos(d["descricao"]):
            if bloco[0] == "texto":
                TextoLeitura(inner, bloco[1]).pack(fill="x")
                continue
            _, linha, feito, texto = bloco
            var = tk.BooleanVar(value=feito)
            cb = ttk.Checkbutton(inner, text=texto, variable=var, state=estado, bootstyle="success",
                                 command=lambda n=linha, v=var, t=texto: self._marcar(n, v.get(), t))
            cb.var = var  # mantém a variável viva
            cb.pack(anchor="w", pady=2, padx=(6, 0))

    def _marcar(self, linha, feito, texto):
        try:
            models.marcar_item(self.did, linha, feito, texto)
        except models.ErroValidacao as e:
            messagebox.showwarning("Checklist", str(e), parent=self)
        self.after_idle(self.app.atualizar_tudo)

    def _timeline(self, inner, eventos, d):
        c = cores()
        cores_tipo = {"abertura": c.primary, "status": c.warning, "comentario": c.secondary,
                      "edicao": c.secondary, "resolucao": c.success, "sub": c.info, "check": c.success}
        for e in eventos:
            linha = ttk.Frame(inner)
            linha.pack(fill="x", pady=3)
            tk.Label(linha, text="●", fg=cores_tipo.get(e["tipo"], c.secondary), bg=c.bg,
                     font=(FONTE, 12)).pack(side="left", anchor="n", padx=(2, 8))
            col = ttk.Frame(linha)
            col.pack(side="left", fill="x", expand=True)
            if e["tipo"] == "abertura":
                titulo = f"Demanda aberta por {d['solicitante']}"
            elif e["tipo"] == "status":
                titulo = f"Status alterado: {e['status_de']} → {e['status_para']}"
            elif e["tipo"] == "comentario":
                titulo = "Nota interna"
            elif e["tipo"] == "edicao":
                titulo = "Edição"
            elif e["tipo"] == "prazo":
                titulo = "Prazo estendido"
            elif e["tipo"] == "sub":
                titulo = "Subdemanda"
            elif e["tipo"] == "check":
                titulo = "Checklist"
            else:
                titulo = "Resolução registrada"
            ttk.Label(col, text=f"{fmt_dt(e['criado_em'])}  —  {titulo}", font=(FONTE, 10, "bold")).pack(anchor="w")
            if e["texto"] and e["tipo"] != "abertura":
                TextoLeitura(col, e["texto"]).pack(fill="x")
            if e["extra"] and e["tipo"] == "resolucao":
                ttk.Label(col, text=f"Causa raiz: {e['extra']}", bootstyle="secondary").pack(anchor="w")
            if e["imagens"] and e["tipo"] != "abertura":
                Miniaturas(col, e["imagens"], lado=96).pack(anchor="w", pady=2)

    # --------------------------------------------------------------- ações
    def _status(self, novo):
        alterar_status(self, self.app, self.did, novo)

    def nova_sub(self):
        dlg = DemandaDialog(self, self.app, pai=self.d)
        self.wait_window(dlg)
        if dlg.resultado:
            self.app.atualizar_tudo()

    def nota(self):
        dlg = NotaDialog(self, self.d)
        self.wait_window(dlg)
        if dlg.ok:
            self.app.atualizar_tudo()

    def editar(self):
        dlg = DemandaDialog(self, self.app, self.d)
        self.wait_window(dlg)
        if dlg.resultado:
            self.app.atualizar_tudo()

    def pdf(self):
        incluir = messagebox.askyesno(
            "Gerar PDF", "Incluir as notas internas no PDF?\n\n"
            "Normalmente o PDF é enviado ao solicitante, então as notas ficam de fora (Não).", parent=self,
            default="no")
        destino = filedialog.asksaveasfilename(
            parent=self, title="Salvar PDF da demanda", defaultextension=".pdf",
            initialfile=f"{self.d['numero']}.pdf", filetypes=[("PDF", "*.pdf")])
        if not destino:
            return
        try:
            relatorios.gerar_pdf(destino, self.did, incluir)
        except PermissionError:
            messagebox.showerror("PDF", "Não foi possível gravar o arquivo. Feche-o se estiver aberto e tente "
                                 "novamente.", parent=self)
            return
        except Exception as e:
            messagebox.showerror("PDF", f"Falha ao gerar o PDF.\n\n{e}", parent=self)
            raise
        if messagebox.askyesno("PDF gerado", f"Arquivo salvo em:\n{destino}\n\nAbrir agora?", parent=self):
            abrir_arquivo(destino)

    def excluir(self):
        n = models.contar_descendentes(self.did)
        extra = f" e também as {n} subdemanda(s) dela" if n else ""
        if not messagebox.askyesno(
                "Excluir demanda", f"Excluir definitivamente a demanda {self.d['numero']}{extra}, com histórico e "
                "imagens?\n\nEsta ação não pode ser desfeita.", icon="warning", default="no", parent=self):
            return
        try:
            models.excluir_demanda(self.did)
        except Exception as e:
            messagebox.showerror("Excluir", f"Não foi possível excluir.\n\n{e}", parent=self)
            raise
        self.app.atualizar_tudo()
        self.destroy()
