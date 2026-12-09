"""Tela de lista de demandas com filtros, busca e cores por status/prioridade."""
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk

import checklist
import metricas
import models
import relatorios
from utils import abrir_arquivo, fmt_dt, fmt_dur
from telas.widgets import COR_PRIORIDADE, COR_SLA, PeriodoBar, fundo_status

TODOS = "Todos"
COLUNAS = [
    ("numero", "Número", 125, "w"), ("titulo", "Título", 270, "w"), ("solicitante", "Solicitante", 150, "w"),
    ("categoria", "Categoria", 125, "w"), ("prioridade", "Prioridade", 90, "center"),
    ("status", "Status", 90, "center"), ("aberta", "Abertura", 130, "center"),
    ("tempo", "Tempo decorrido", 120, "center"), ("prazo", "Prazo (SLA)", 190, "center"),
]
_RANK_PRIO = {p: i for i, p in enumerate(models.PRIORIDADES)}
_RANK_STATUS = {s: i for i, s in enumerate(models.STATUS)}


class TelaLista(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self._sort = ("aberta", True)
        self._sol_map, self._cat_map = {}, {}
        self._job = None
        self._dados = []
        self._cache = {}

        f1 = ttk.Frame(self)
        f1.pack(fill="x")
        ttk.Label(f1, text="Busca:").pack(side="left")
        self.busca = tk.StringVar()
        self.e_busca = ttk.Entry(f1, textvariable=self.busca, width=30)
        self.e_busca.pack(side="left", padx=(4, 12))
        self.busca.trace_add("write", lambda *a: self._agendar())
        self.cb_status = self._combo(f1, "Status", [TODOS] + models.STATUS, 11)
        self.cb_sol = self._combo(f1, "Solicitante", [TODOS], 24)
        self.cb_cat = self._combo(f1, "Categoria", [TODOS], 18)
        self.cb_prio = self._combo(f1, "Prioridade", [TODOS] + models.PRIORIDADES, 10)

        f2 = ttk.Frame(self)
        f2.pack(fill="x", pady=(8, 8))
        self.periodo = PeriodoBar(f2, self.refresh)
        self.periodo.pack(side="left")
        ttk.Button(f2, text="Limpar filtros", bootstyle="secondary-outline", command=self.limpar).pack(
            side="left", padx=12)
        self.so_principais = tk.BooleanVar(value=False)
        ttk.Checkbutton(f2, text="Ocultar subdemandas", variable=self.so_principais,
                        command=self.refresh).pack(side="left")
        ttk.Button(f2, text="Exportar Excel", bootstyle="success-outline", command=self.exportar).pack(side="right")
        ttk.Button(f2, text="Abrir", bootstyle="primary", command=self.abrir).pack(side="right", padx=8)
        ttk.Button(f2, text="+ Nova demanda (Ctrl+N)", bootstyle="primary",
                   command=app.nova_demanda).pack(side="right")

        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(corpo, columns=[c[0] for c in COLUNAS], show="headings", selectmode="browse")
        for k, t, w, anc in COLUNAS:
            self.tree.heading(k, text=t, command=lambda k=k: self._ordenar(k))
            self.tree.column(k, width=w, anchor=anc, stretch=(k == "titulo"))
        vsb = ttk.Scrollbar(corpo, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.abrir())
        self.tree.bind("<Return>", lambda e: self.abrir())
        self.rodape = ttk.Label(self, text="", bootstyle="secondary")
        self.rodape.pack(anchor="w", pady=(6, 0))
        ttk.Style().configure("Treeview", rowheight=26)
        self.retema()
        self.carregar_filtros()

    def _combo(self, pai, rotulo, valores, largura):
        ttk.Label(pai, text=rotulo + ":").pack(side="left")
        cb = ttk.Combobox(pai, values=valores, state="readonly", width=largura)
        cb.set(TODOS)
        cb.pack(side="left", padx=(4, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        return cb

    # ---------------------------------------------------------------- tema
    def retema(self):
        for st in models.STATUS:
            self.tree.tag_configure("st_" + st, background=fundo_status(st))
        for p, cor in COR_PRIORIDADE.items():
            fonte = ("Segoe UI", 9, "bold") if p in ("Alta", "Urgente") else ("Segoe UI", 9)
            if p in ("Média",):
                self.tree.tag_configure("pr_" + p, font=fonte)
            else:
                self.tree.tag_configure("pr_" + p, foreground=cor, font=fonte)
        self.tree.tag_configure("sla_atrasada", foreground=COR_SLA["atrasada"], font=("Segoe UI", 9, "bold"))
        self.tree.tag_configure("sla_vencendo", foreground=COR_SLA["vencendo"], font=("Segoe UI", 9, "bold"))

    # -------------------------------------------------------------- filtros
    def carregar_filtros(self):
        sols = models.listar_solicitantes()
        self._sol_map = {models.rotulo_solicitante(s): s["id"] for s in sols}
        cats = models.listar_categorias()
        self._cat_map = {c["nome"]: c["id"] for c in cats}
        self._cat_map["Sem categoria"] = -1
        self._atualizar_combo(self.cb_sol, list(self._sol_map))
        self._atualizar_combo(self.cb_cat, list(self._cat_map))

    @staticmethod
    def _atualizar_combo(cb, valores):
        atual = cb.get()
        cb.configure(values=[TODOS] + valores)
        cb.set(atual if atual in valores else TODOS)

    def limpar(self):
        for cb in (self.cb_status, self.cb_sol, self.cb_cat, self.cb_prio):
            cb.set(TODOS)
        self.busca.set("")
        self.so_principais.set(False)
        self.periodo.definir("Todo o período")
        self.refresh()

    def focar_busca(self):
        self.e_busca.focus_set()
        self.e_busca.selection_range(0, "end")

    def _agendar(self):
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(250, self.refresh)

    def filtros(self):
        de, ate = self.periodo.get_range()
        v = lambda cb: None if cb.get() == TODOS else cb.get()
        return dict(status=v(self.cb_status), solicitante_id=self._sol_map.get(self.cb_sol.get()),
                    categoria_id=self._cat_map.get(self.cb_cat.get()), prioridade=v(self.cb_prio),
                    de=de, ate=ate, texto=self.busca.get(), somente_principais=self.so_principais.get())

    # ------------------------------------------------------------- listagem
    def refresh(self):
        self._job = None
        try:
            filtros = self.filtros()
        except ValueError as e:
            self.rodape.configure(text=f"⚠ {e}", bootstyle="danger")
            return
        self.rodape.configure(bootstyle="secondary")
        self._dados = models.listar_demandas(**filtros)
        self._desenhar()

    def _chave(self, d, cfg, agora):
        k, _ = self._sort
        info = models.sla_info(d, agora, cfg)
        return {
            "numero": d["numero"], "titulo": d["titulo"].lower(), "solicitante": d["solicitante"].lower(),
            "categoria": d["categoria"].lower(), "prioridade": _RANK_PRIO[d["prioridade"]],
            "status": _RANK_STATUS[d["status"]], "aberta": d["aberta_em"],
            "tempo": models.tempo_decorrido(d, agora, cfg["cal"]),
            "prazo": info["restante"] if d["status"] != "Concluído" else float("inf"),
        }[k]

    @staticmethod
    def _titulo(d):
        """Subdemanda ganha '↳'; demanda com subdemandas mostra o progresso [concluídas/total]."""
        t = ("↳ " if d["pai_id"] else "") + d["titulo"]
        if d["n_sub"]:
            t += f"   [{d['n_sub_concl']}/{d['n_sub']} sub]"
        feitos, total = checklist.progresso(d["descricao"])
        return f"{t}   [☑ {feitos}/{total}]" if total else t

    def _ordenar(self, coluna):
        atual, desc = self._sort
        self._sort = (coluna, not desc if atual == coluna else False)
        self._desenhar()

    def _desenhar(self):
        agora, cfg = datetime.now(), models.sla_config()
        ordem = sorted(self._dados, key=lambda d: self._chave(d, cfg, agora), reverse=self._sort[1])
        atrasadas, desejadas = 0, []
        for d in ordem:
            info = models.sla_info(d, agora, cfg)
            tempo = fmt_dur(models.tempo_decorrido(d, agora, cfg["cal"]))
            prazo = info["texto"]
            fg = "pr_" + d["prioridade"]
            if info["estado"] == "atrasada":
                prazo, fg = "⚠ " + prazo, "sla_atrasada"
                atrasadas += 1
            elif info["estado"] == "vencendo":
                prazo, fg = "⏳ " + prazo, "sla_vencendo"
            elif info["estado"] == "estourado":
                prazo = "✖ " + prazo
            elif info["estado"] == "cumprido":
                prazo = "✔ " + prazo
            desejadas.append((str(d["id"]), ("st_" + d["status"], fg), (
                d["numero"], self._titulo(d), d["solicitante"], d["categoria"], d["prioridade"], d["status"],
                fmt_dt(d["aberta_em"]), tempo, prazo)))
        self._aplicar(desejadas)
        extra = f"  •  {atrasadas} atrasada(s)" if atrasadas else ""
        self.rodape.configure(text=f"{len(ordem)} demanda(s){extra}  •  duplo clique para abrir  •  "
                                   "clique no cabeçalho para ordenar")

    def _aplicar(self, desejadas):
        """Atualiza a tabela mexendo só nas linhas que mudaram (mantém seleção e rolagem)."""
        novas = {iid for iid, _, _ in desejadas}
        sobram = [i for i in self.tree.get_children() if i not in novas]
        if sobram:
            self.tree.delete(*sobram)
            for i in sobram:
                self._cache.pop(i, None)
        for iid, tags, valores in desejadas:
            if not self.tree.exists(iid):
                self.tree.insert("", "end", iid=iid, tags=tags, values=valores)
            elif self._cache.get(iid) != (tags, valores):
                self.tree.item(iid, tags=tags, values=valores)
            self._cache[iid] = (tags, valores)
        ordem = [iid for iid, _, _ in desejadas]
        if list(self.tree.get_children()) != ordem:
            self.tree.set_children("", *ordem)

    # ----------------------------------------------------------------- ações
    def abrir(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Abrir demanda", "Selecione uma demanda na lista.", parent=self.winfo_toplevel())
            return
        self.app.abrir_detalhe(int(sel[0]))

    def exportar(self):
        try:
            de, ate = self.periodo.get_range()
        except ValueError as e:
            messagebox.showwarning("Período inválido", str(e), parent=self.winfo_toplevel())
            return
        if not self._dados:
            messagebox.showinfo("Exportar", "Não há demandas na lista filtrada para exportar.",
                                parent=self.winfo_toplevel())
            return
        destino = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title="Exportar para Excel", defaultextension=".xlsx",
            initialfile=f"demandas_{datetime.now():%Y-%m-%d}.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not destino:
            return
        try:
            ordem = sorted(self._dados, key=lambda d: d["aberta_em"])
            relatorios.exportar_excel(destino, ordem, metricas.calcular(de, ate))
        except PermissionError:
            messagebox.showerror("Exportar", "Não foi possível gravar o arquivo. Se ele estiver aberto no Excel, "
                                 "feche-o e tente novamente.", parent=self.winfo_toplevel())
            return
        except Exception as e:
            messagebox.showerror("Exportar", f"Falha ao exportar.\n\n{e}", parent=self.winfo_toplevel())
            raise
        if messagebox.askyesno("Exportação concluída", f"Arquivo salvo em:\n{destino}\n\nAbrir agora?",
                               parent=self.winfo_toplevel()):
            abrir_arquivo(destino)
