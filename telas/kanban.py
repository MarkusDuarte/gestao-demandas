"""Quadro Kanban com arrastar-e-soltar entre colunas."""
import tkinter as tk
from datetime import datetime, timedelta

import ttkbootstrap as ttk

import checklist
import models
from utils import fmt_dt, fmt_dur
from telas.dialogos import alterar_status
from telas.widgets import COR_PRIORIDADE, COR_SLA, COR_STATUS, FONTE, ScrollFrame, cores

DIAS_CONCLUIDAS = 30
LIMITE_DRAG = 6
CARTOES_POR_VEZ = 20  # muitos cartões de uma vez deixam a tela lenta


class TelaKanban(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self._drag = None
        self._colunas = {}
        self._cartoes = {}
        self._limites = {s: CARTOES_POR_VEZ for s in models.STATUS}
        topo = ttk.Frame(self)
        topo.pack(fill="x", pady=(0, 8))
        ttk.Label(topo, text="Arraste os cartões entre as colunas para mudar o status. "
                  f"Concluídas: últimos {DIAS_CONCLUIDAS} dias.", bootstyle="secondary").pack(side="left")
        ttk.Button(topo, text="+ Nova demanda", bootstyle="primary", command=app.nova_demanda).pack(side="right")
        quadro = ttk.Frame(self)
        quadro.pack(fill="both", expand=True)
        for i, st in enumerate(models.STATUS):
            quadro.columnconfigure(i, weight=1, uniform="col")
            col = ttk.Labelframe(quadro, text="", padding=4)
            col.grid(row=0, column=i, sticky="nsew", padx=5)
            quadro.rowconfigure(0, weight=1)
            cab = tk.Label(col, text=st, font=(FONTE, 11, "bold"), fg="#ffffff", bg=COR_STATUS[st], pady=4)
            cab.pack(fill="x")
            sf = ScrollFrame(col)
            sf.pack(fill="both", expand=True, pady=(4, 0))
            self._colunas[st] = {"frame": col, "cab": cab, "scroll": sf, "ordem": [], "mais": None}

    def retema(self):
        for st, col in self._colunas.items():
            col["scroll"].retema()
            col["scroll"].limpar()
            col["ordem"], col["mais"] = [], None
        self._cartoes.clear()

    # ------------------------------------------------------------- desenho
    def refresh(self):
        agora = datetime.now()
        limite = agora - timedelta(days=DIAS_CONCLUIDAS)
        cfg = models.sla_config()
        grupos = {s: [] for s in models.STATUS}
        for d in models.listar_demandas():
            if d["status"] == "Concluído" and d["concluida_dt"] and d["concluida_dt"] < limite:
                continue
            grupos[d["status"]].append(d)
        grupos["Concluído"].sort(key=lambda d: d["concluida_dt"] or d["aberta_dt"], reverse=True)
        for st in ("Aberto", "Em análise"):
            grupos[st].sort(key=lambda d: (-models.PRIORIDADES.index(d["prioridade"]), d["aberta_dt"]))
        visiveis = {d["id"] for st in grupos for d in grupos[st][:self._limites[st]]}
        for did in [i for i in self._cartoes if i not in visiveis]:
            self._cartoes.pop(did)["w"].destroy()
        for st, col in self._colunas.items():
            col["cab"].configure(text=f"{st}  ({len(grupos[st])})")
            self._coluna(st, col, grupos[st], cfg, agora)

    def _coluna(self, st, col, demandas, cfg, agora):
        ordem, recriou = [], False
        for d in demandas[:self._limites[st]]:
            info = models.sla_info(d, agora, cfg)
            feitos, total = checklist.progresso(d["descricao"])
            assinatura = (st, d["titulo"], d["prioridade"], d["solicitante"], d["categoria"], d["pai_numero"],
                          d["n_sub"], d["n_sub_concl"], feitos, total, info["estado"])
            rodape = f"{fmt_dt(d['aberta_em'])}  •  {fmt_dur(models.tempo_decorrido(d, agora, cfg['cal']))}"
            alerta = None
            if info["estado"] in ("atrasada", "vencendo", "estourado"):
                alerta = f"{'⏳' if info['estado'] == 'vencendo' else '⚠'} {info['texto']}"
            c = self._cartoes.get(d["id"])
            if c is None or c["assinatura"] != assinatura:
                if c is not None:
                    c["w"].destroy()
                c = self._cartoes[d["id"]] = self._cartao(col["scroll"].inner, d, info, rodape, alerta)
                c["assinatura"] = assinatura
                recriou = True
            else:  # só os textos de tempo mudam: atualiza sem recriar o cartão
                if c["rodape_txt"] != rodape:
                    c["rodape"].configure(text=rodape)
                    c["rodape_txt"] = rodape
                if alerta and c["alerta_txt"] != alerta:
                    c["alerta"].configure(text=alerta)
                    c["alerta_txt"] = alerta
            c["d"] = d
            ordem.append(d["id"])
        escondidas = len(demandas) - len(ordem)
        if recriou or ordem != col["ordem"] or escondidas != col.get("escondidas"):
            if col["mais"] is not None:
                col["mais"].destroy()
                col["mais"] = None
            for did in ordem:
                self._cartoes[did]["w"].pack_forget()
            for did in ordem:
                self._cartoes[did]["w"].pack(fill="x", padx=2, pady=4)
            if escondidas > 0:
                col["mais"] = ttk.Button(col["scroll"].inner, text=f"Mostrar mais ({escondidas})",
                                         bootstyle="secondary-outline", command=lambda s=st: self._mais(s))
                col["mais"].pack(fill="x", padx=2, pady=6)
            col["ordem"], col["escondidas"] = ordem, escondidas

    def _mais(self, st):
        self._limites[st] += CARTOES_POR_VEZ
        self.refresh()

    def _cartao(self, pai, d, info, rodape, alerta):
        c = cores()
        borda = COR_SLA["atrasada"] if info["estado"] == "atrasada" else c.border
        card = tk.Frame(pai, bg=c.inputbg, highlightbackground=borda, highlightthickness=1, cursor="hand2")
        tk.Frame(card, bg=COR_PRIORIDADE[d["prioridade"]], width=6).pack(side="left", fill="y")
        corpo = tk.Frame(card, bg=c.inputbg, padx=8, pady=6)
        corpo.pack(side="left", fill="both", expand=True)

        def linha(texto, fg=c.inputfg, fonte=(FONTE, 8), **kw):
            lb = tk.Label(corpo, text=texto, bg=c.inputbg, fg=fg, font=fonte, anchor="w", justify="left", **kw)
            lb.pack(fill="x")
            return lb

        linha(f"{d['numero']}  •  {d['prioridade']}", COR_PRIORIDADE[d["prioridade"]], (FONTE, 8, "bold"))
        linha(d["titulo"], fonte=(FONTE, 10, "bold"), wraplength=250)
        if d["pai_numero"]:
            linha(f"↳ sub de {d['pai_numero']}", fonte=(FONTE, 8, "italic"))
        if d["n_sub"]:
            linha(f"Subdemandas: {d['n_sub_concl']}/{d['n_sub']} concluídas",
                  COR_SLA["ok"] if d["n_sub_concl"] == d["n_sub"] else COR_SLA["vencendo"], (FONTE, 8, "bold"))
        feitos, total = checklist.progresso(d["descricao"])
        if total:
            linha(f"☑ Checklist: {feitos}/{total}", COR_SLA["ok"] if feitos == total else c.inputfg,
                  (FONTE, 8, "bold"))
        linha(f"{d['solicitante']}  •  {d['categoria']}", wraplength=250)
        lb_rodape = linha(rodape)
        lb_alerta = linha(alerta, COR_SLA[info["estado"]], (FONTE, 8, "bold")) if alerta else None
        self._ligar(card, d["id"])
        return {"w": card, "rodape": lb_rodape, "rodape_txt": rodape, "alerta": lb_alerta, "alerta_txt": alerta}

    def _ligar(self, w, did):
        w.bind("<ButtonPress-1>", lambda e, i=did: self._press(e, self._cartoes[i]["d"]))
        w.bind("<B1-Motion>", self._motion)
        w.bind("<ButtonRelease-1>", self._release)
        for f in w.winfo_children():
            self._ligar(f, did)

    # ---------------------------------------------------------------- drag
    def _press(self, e, d):
        self._drag = {"d": d, "x": e.x_root, "y": e.y_root, "ghost": None, "moved": False}

    def _coluna_em(self, x, y):
        for st, col in self._colunas.items():
            f = col["frame"]
            if f.winfo_rootx() <= x <= f.winfo_rootx() + f.winfo_width() and \
                    f.winfo_rooty() <= y <= f.winfo_rooty() + f.winfo_height():
                return st
        return None

    def _destacar(self, alvo):
        c = cores()
        for st, col in self._colunas.items():
            col["frame"].configure(bootstyle="primary" if st == alvo else "default")
            col["cab"].configure(bg=COR_STATUS[st])

    def _motion(self, e):
        dr = self._drag
        if not dr:
            return
        if not dr["moved"]:
            if abs(e.x_root - dr["x"]) + abs(e.y_root - dr["y"]) < LIMITE_DRAG:
                return
            dr["moved"] = True
            g = tk.Toplevel(self)
            g.overrideredirect(True)
            g.attributes("-topmost", True)
            try:
                g.attributes("-alpha", 0.85)
            except tk.TclError:
                pass
            tk.Label(g, text=f"{dr['d']['numero']}\n{dr['d']['titulo'][:40]}", bg=COR_PRIORIDADE[dr["d"]["prioridade"]],
                     fg="#ffffff", font=(FONTE, 9, "bold"), padx=10, pady=6, justify="left").pack()
            dr["ghost"] = g
            self.configure(cursor="fleur")
        dr["ghost"].geometry(f"+{e.x_root + 12}+{e.y_root + 12}")
        self._destacar(self._coluna_em(e.x_root, e.y_root))

    def _release(self, e):
        dr, self._drag = self._drag, None
        if not dr:
            return
        if dr["ghost"]:
            dr["ghost"].destroy()
        self.configure(cursor="")
        self._destacar(None)
        if not dr["moved"]:
            self.app.abrir_detalhe(dr["d"]["id"])
            return
        alvo = self._coluna_em(e.x_root, e.y_root)
        if alvo and alvo != dr["d"]["status"]:
            # adia: os cartões serão recriados durante a atualização
            self.after_idle(lambda: alterar_status(self.winfo_toplevel(), self.app, dr["d"]["id"], alvo))
