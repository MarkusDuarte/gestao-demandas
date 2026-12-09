"""Cadastros (solicitantes e categorias) e tela de configurações (SLA, tema, backup)."""
import tkinter as tk
from tkinter import messagebox, simpledialog

import ttkbootstrap as ttk

import calendario
import db
import models
import relatorios
from utils import abrir_arquivo, normalizar
from telas.dialogos import SolicitanteDialog
from telas.widgets import ScrollFrame, criar_texto


class TelaCadastros(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self.columnconfigure(0, weight=3, uniform="c")
        self.columnconfigure(1, weight=2, uniform="c")
        self.rowconfigure(0, weight=1)
        self._montar_solicitantes()
        self._montar_categorias()

    # ----------------------------------------------------------- solicitantes
    def _montar_solicitantes(self):
        lf = ttk.Labelframe(self, text="Solicitantes", padding=8)
        lf.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        barra = ttk.Frame(lf)
        barra.pack(fill="x", pady=(0, 6))
        self.busca = tk.StringVar()
        self.busca.trace_add("write", lambda *a: self.refresh())
        ttk.Entry(barra, textvariable=self.busca, width=22).pack(side="left")
        ttk.Label(barra, text="buscar", bootstyle="secondary").pack(side="left", padx=4)
        ttk.Button(barra, text="Excluir", bootstyle="danger-outline", command=self.sol_excluir).pack(side="right")
        ttk.Button(barra, text="Ativar/Desativar", bootstyle="secondary-outline",
                   command=self.sol_alternar).pack(side="right", padx=6)
        ttk.Button(barra, text="Editar", bootstyle="secondary-outline", command=self.sol_editar).pack(side="right")
        ttk.Button(barra, text="+ Novo", bootstyle="success", command=self.sol_novo).pack(side="right", padx=6)
        cols = [("nome", "Nome", 170), ("setor", "Setor / Filial", 120), ("email", "E-mail", 170),
                ("telefone", "Telefone", 100), ("ativo", "Ativo", 50)]
        self.t_sol = ttk.Treeview(lf, columns=[c[0] for c in cols], show="headings", selectmode="browse")
        for k, t, w in cols:
            self.t_sol.heading(k, text=t)
            self.t_sol.column(k, width=w, anchor="center" if k == "ativo" else "w")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.t_sol.yview)
        self.t_sol.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.t_sol.pack(fill="both", expand=True)
        self.t_sol.bind("<Double-1>", lambda e: self.sol_editar())

    def _sel(self, tree):
        s = tree.selection()
        if not s:
            messagebox.showinfo("Seleção", "Selecione um item na lista.", parent=self.winfo_toplevel())
            return None
        return int(s[0])

    def sol_novo(self):
        dlg = SolicitanteDialog(self.winfo_toplevel())
        self.wait_window(dlg)
        if dlg.resultado:
            self.app.atualizar_tudo()

    def sol_editar(self):
        sid = self._sel(self.t_sol)
        if sid:
            dlg = SolicitanteDialog(self.winfo_toplevel(), models.obter_solicitante(sid))
            self.wait_window(dlg)
            if dlg.resultado:
                self.app.atualizar_tudo()

    def sol_alternar(self):
        sid = self._sel(self.t_sol)
        if sid:
            models.alternar_solicitante(sid)
            self.app.atualizar_tudo()

    def sol_excluir(self):
        sid = self._sel(self.t_sol)
        if not sid:
            return
        s = models.obter_solicitante(sid)
        if not messagebox.askyesno("Excluir solicitante", f"Excluir \"{s['nome']}\"?", parent=self.winfo_toplevel()):
            return
        try:
            models.excluir_solicitante(sid)
        except models.ErroValidacao as e:
            messagebox.showwarning("Não foi possível excluir", str(e), parent=self.winfo_toplevel())
            return
        self.app.atualizar_tudo()

    # ------------------------------------------------------------- categorias
    def _montar_categorias(self):
        lf = ttk.Labelframe(self, text="Categorias", padding=8)
        lf.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        barra = ttk.Frame(lf)
        barra.pack(fill="x", pady=(0, 6))
        ttk.Button(barra, text="+ Nova", bootstyle="success", command=self.cat_nova).pack(side="left")
        ttk.Button(barra, text="Renomear", bootstyle="secondary-outline", command=self.cat_editar).pack(
            side="left", padx=6)
        ttk.Button(barra, text="Ativar/Desativar", bootstyle="secondary-outline",
                   command=self.cat_alternar).pack(side="left")
        ttk.Button(barra, text="Excluir", bootstyle="danger-outline", command=self.cat_excluir).pack(side="right")
        self.t_cat = ttk.Treeview(lf, columns=("nome", "ativo"), show="headings", selectmode="browse")
        self.t_cat.heading("nome", text="Categoria")
        self.t_cat.heading("ativo", text="Ativa")
        self.t_cat.column("nome", width=200)
        self.t_cat.column("ativo", width=60, anchor="center")
        self.t_cat.pack(fill="both", expand=True)
        self.t_cat.bind("<Double-1>", lambda e: self.cat_editar())

    def _pedir_nome(self, titulo, inicial=""):
        return simpledialog.askstring(titulo, "Nome da categoria:", initialvalue=inicial,
                                      parent=self.winfo_toplevel())

    def cat_nova(self):
        nome = self._pedir_nome("Nova categoria")
        if nome is not None:
            self._salvar_cat(None, nome)

    def cat_editar(self):
        cid = self._sel(self.t_cat)
        if cid:
            atual = next(c["nome"] for c in models.listar_categorias() if c["id"] == cid)
            nome = self._pedir_nome("Renomear categoria", atual)
            if nome is not None:
                self._salvar_cat(cid, nome)

    def _salvar_cat(self, cid, nome):
        try:
            models.salvar_categoria(cid, nome)
        except models.ErroValidacao as e:
            messagebox.showwarning("Categoria", str(e), parent=self.winfo_toplevel())
            return
        self.app.atualizar_tudo()

    def cat_alternar(self):
        cid = self._sel(self.t_cat)
        if cid:
            models.alternar_categoria(cid)
            self.app.atualizar_tudo()

    def cat_excluir(self):
        cid = self._sel(self.t_cat)
        if not cid:
            return
        if not messagebox.askyesno("Excluir categoria", "Excluir a categoria selecionada?",
                                   parent=self.winfo_toplevel()):
            return
        try:
            models.excluir_categoria(cid)
        except models.ErroValidacao as e:
            messagebox.showwarning("Não foi possível excluir", str(e), parent=self.winfo_toplevel())
            return
        self.app.atualizar_tudo()

    # ---------------------------------------------------------------- listas
    def refresh(self):
        termo = normalizar(self.busca.get())
        sel_s, sel_c = self.t_sol.selection(), self.t_cat.selection()
        self.t_sol.delete(*self.t_sol.get_children())
        for s in models.listar_solicitantes():
            if termo and termo not in normalizar(f"{s['nome']} {s['setor']} {s['email']}"):
                continue
            self.t_sol.insert("", "end", iid=str(s["id"]), values=(
                s["nome"], s["setor"], s["email"], s["telefone"], "Sim" if s["ativo"] else "Não"))
        self.t_cat.delete(*self.t_cat.get_children())
        for c in models.listar_categorias():
            self.t_cat.insert("", "end", iid=str(c["id"]), values=(c["nome"], "Sim" if c["ativo"] else "Não"))
        for tree, sel in ((self.t_sol, sel_s), (self.t_cat, sel_c)):
            if sel and tree.exists(sel[0]):
                tree.selection_set(sel[0])


class TelaConfig(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=(14, 14, 4, 14))
        self.app = app
        self.rolagem = ScrollFrame(self)
        self.rolagem.pack(fill="both", expand=True)
        pagina = self.rolagem.inner

        sla = ttk.Labelframe(pagina, text="Prazo por prioridade (SLA)", padding=12)
        sla.pack(fill="x")
        ttk.Label(sla, text="Tempo máximo (em horas de dias trabalhados) para resolver cada demanda, contado a partir da "
                  "abertura.", bootstyle="secondary").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        cfg = models.sla_config()
        self.vars = {}
        for i, p in enumerate(reversed(models.PRIORIDADES), 1):
            ttk.Label(sla, text=p, width=10, font=("Segoe UI", 10, "bold")).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=f"{cfg['horas'][p]:g}")
            self.vars[p] = v
            ttk.Entry(sla, textvariable=v, width=8, justify="center").grid(row=i, column=1, padx=4)
            ttk.Label(sla, text="horas").grid(row=i, column=2, sticky="w")
            lbl = ttk.Label(sla, text="", bootstyle="secondary")
            lbl.grid(row=i, column=3, sticky="w", padx=12)
            v.trace_add("write", lambda *a, v=v, l=lbl: self._equiv(v, l))
            self._equiv(v, lbl)
        ttk.Label(sla, text="Alertar \"perto de vencer\" ao consumir").grid(row=5, column=0, columnspan=2,
                                                                          sticky="w", pady=(10, 0))
        self.alerta = tk.StringVar(value=f"{cfg['alerta'] * 100:g}")
        ttk.Entry(sla, textvariable=self.alerta, width=6, justify="center").grid(row=5, column=2, pady=(10, 0))
        ttk.Label(sla, text="% do prazo").grid(row=5, column=3, sticky="w", padx=12, pady=(10, 0))
        ttk.Button(sla, text="Salvar prazos", bootstyle="primary", command=self.salvar_sla).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))

        self._montar_calendario(pagina)

        fl = ttk.Labelframe(pagina, text="Fluxo automático", padding=12)
        fl.pack(fill="x", pady=(12, 0))
        ativo, seg = models.auto_analise_config()
        self.auto_ativo = tk.BooleanVar(value=ativo)
        self.auto_seg = tk.StringVar(value=str(seg))
        ttk.Checkbutton(fl, text="Passar para \"Em análise\" automaticamente se ficar em aberto por mais de",
                        variable=self.auto_ativo, bootstyle="round-toggle",
                        command=lambda: self.salvar_auto(silencioso=True)).grid(row=0, column=0, sticky="w")
        e_seg = ttk.Entry(fl, textvariable=self.auto_seg, width=6, justify="center")
        e_seg.grid(row=0, column=1, padx=6)
        ttk.Label(fl, text="segundos").grid(row=0, column=2, sticky="w")
        ttk.Label(fl, text="Nota em demanda atrasada estende o prazo para pelo menos agora +").grid(
            row=1, column=0, sticky="w", pady=(10, 0))
        self.ext_h = tk.StringVar(value=f"{models.extensao_nota_horas():g}")
        e_ext = ttk.Entry(fl, textvariable=self.ext_h, width=6, justify="center")
        e_ext.grid(row=1, column=1, padx=6, pady=(10, 0))
        ttk.Label(fl, text="horas (0 desliga)").grid(row=1, column=2, sticky="w", pady=(10, 0))
        ttk.Label(fl, text="Atenção: com a passagem automática ligada, o \"tempo médio até iniciar análise\" das "
                  "métricas fica próximo desse valor.", bootstyle="secondary").grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Button(fl, text="Salvar fluxo automático", bootstyle="primary", command=self.salvar_auto).grid(
            row=3, column=0, sticky="w", pady=(10, 0))
        for e in (e_ext, e_seg):  # Enter salva com confirmação; sair do campo salva em silêncio
            e.bind("<Return>", lambda ev: self.salvar_auto())
            e.bind("<FocusOut>", lambda ev: self.salvar_auto(silencioso=True))

        ap = ttk.Labelframe(pagina, text="Aparência", padding=12)
        ap.pack(fill="x", pady=12)
        self.escuro = tk.BooleanVar(value=app.tema_escuro())
        ttk.Checkbutton(ap, text="Tema escuro", variable=self.escuro, bootstyle="round-toggle",
                        command=lambda: app.alternar_tema(self.escuro.get())).pack(anchor="w")

        bk = ttk.Labelframe(pagina, text="Backup e dados", padding=12)
        bk.pack(fill="x")
        ttk.Label(bk, text=f"Banco: {db.DB_PATH}\nAnexos: {db.ANEXOS_DIR}\nBackups: {db.BACKUP_DIR}",
                  bootstyle="secondary", justify="left").pack(anchor="w", pady=(0, 8))
        ttk.Button(bk, text="Fazer backup agora (.zip)", bootstyle="success", command=app.backup).pack(anchor="w")

    def retema(self):
        self.rolagem.retema()

    def _montar_calendario(self, pagina):
        lf = ttk.Labelframe(pagina, text="Dias não trabalhados", padding=12)
        lf.pack(fill="x", pady=(12, 0))
        ttk.Label(lf, text="Os dias marcados não contam no tempo decorrido, no prazo (SLA) nem nas métricas.",
                  bootstyle="secondary").pack(anchor="w", pady=(0, 8))
        folgas, feriados, _ = models.calendario_config()
        linha = ttk.Frame(lf)
        linha.pack(anchor="w")
        self.folgas = []
        for i, nome in enumerate(calendario.DIAS_SEMANA):
            v = tk.BooleanVar(value=i in folgas)
            self.folgas.append(v)
            ttk.Checkbutton(linha, text=nome, variable=v).pack(side="left", padx=(0, 14))
        ttk.Label(lf, text="Feriados e folgas (dd/mm/aaaa, separados por vírgula ou um por linha):").pack(
            anchor="w", pady=(10, 4))
        f, self.txt_feriados = criar_texto(lf, 3)
        f.pack(fill="x")
        self.txt_feriados.insert("1.0", ", ".join(d.strftime("%d/%m/%Y") for d in sorted(feriados)))
        ttk.Button(lf, text="Salvar dias não trabalhados", bootstyle="primary",
                   command=self.salvar_dias).pack(anchor="w", pady=(10, 0))

    def salvar_dias(self):
        try:
            models.salvar_calendario([i for i, v in enumerate(self.folgas) if v.get()],
                                     self.txt_feriados.get("1.0", "end"))
        except models.ErroValidacao as e:
            messagebox.showwarning("Dias não trabalhados", str(e), parent=self.winfo_toplevel())
            return
        self.app.atualizar_tudo()
        messagebox.showinfo("Dias não trabalhados", "Salvo e aplicado a todas as demandas.",
                            parent=self.winfo_toplevel())

    @staticmethod
    def _equiv(var, lbl):
        try:
            h = float(var.get().replace(",", "."))
            lbl.configure(text=f"= {h / 24:.1f} dia(s)" if h >= 24 else "")
        except ValueError:
            lbl.configure(text="valor inválido")

    def salvar_auto(self, silencioso=False):
        try:
            models.salvar_auto_analise(self.auto_ativo.get(), self.auto_seg.get())
            models.salvar_extensao_nota(self.ext_h.get())
        except models.ErroValidacao as e:
            if not silencioso:
                messagebox.showwarning("Fluxo automático", str(e), parent=self.winfo_toplevel())
            return
        if not silencioso:
            self.app.atualizar_tudo()
            messagebox.showinfo("Fluxo automático", "Configuração salva.", parent=self.winfo_toplevel())

    def salvar_sla(self):
        try:
            horas = {p: float(v.get().replace(",", ".")) for p, v in self.vars.items()}
            alerta = float(self.alerta.get().replace(",", "."))
        except ValueError:
            messagebox.showwarning("Prazos", "Informe apenas números nos prazos e no percentual de alerta.",
                                   parent=self.winfo_toplevel())
            return
        try:
            models.salvar_sla(horas, alerta)
        except models.ErroValidacao as e:
            messagebox.showwarning("Prazos", str(e), parent=self.winfo_toplevel())
            return
        self.app.atualizar_tudo()
        messagebox.showinfo("Prazos", "Prazos salvos e aplicados a todas as demandas.", parent=self.winfo_toplevel())
