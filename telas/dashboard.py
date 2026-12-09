"""Painel de métricas com cartões e gráficos (matplotlib embutido)."""
import math
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

import ttkbootstrap as ttk  # noqa: E402

import metricas  # noqa: E402
import models  # noqa: E402
import relatorios  # noqa: E402
from utils import abrir_arquivo, fmt_dur  # noqa: E402
from telas.widgets import COR_PRIORIDADE, FONTE, PeriodoBar, ScrollFrame, cores  # noqa: E402

GRANS = {"Por dia": "dia", "Por semana": "semana", "Por mês": "mes"}
GRAFICOS = [
    ("solicitante", "Demandas por solicitante (ranking)"),
    ("categoria", "Demandas por categoria"),
    ("prioridade", "Demandas por prioridade"),
    ("serie", "Volume: abertas x concluídas"),
    ("causas", "Causas raiz mais recorrentes"),
    ("sla", "Cumprimento do prazo (SLA) por prioridade"),
]


def _cortar(txt, n=24):
    return txt if len(txt) <= n else txt[: n - 1] + "…"


class TelaDashboard(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self.dados = None
        topo = ttk.Frame(self)
        topo.pack(fill="x", pady=(0, 8))
        self.periodo = PeriodoBar(topo, self.atualizar, padrao="Últimos 30 dias")
        self.periodo.pack(side="left")
        self.gran = ttk.Combobox(topo, values=list(GRANS), state="readonly", width=11)
        self.gran.set("Por dia")
        self.gran.pack(side="left", padx=12)
        self.gran.bind("<<ComboboxSelected>>", lambda e: self.atualizar())
        self.com_checklist = tk.BooleanVar(value=metricas.contar_checklist())
        ttk.Checkbutton(topo, text="Contar checklist como subdemandas", variable=self.com_checklist,
                        command=self._alternar_checklist).pack(side="left")
        ttk.Button(topo, text="Exportar Excel", bootstyle="success-outline", command=self.exportar).pack(side="right")
        ttk.Button(topo, text="Atualizar", bootstyle="secondary-outline", command=self.atualizar).pack(
            side="right", padx=8)

        self.scroll = ScrollFrame(self)
        self.scroll.pack(fill="both", expand=True)
        inner = self.scroll.inner
        self.cartoes = ttk.Frame(inner)
        self.cartoes.pack(fill="x", pady=(0, 6))
        self.grade = ttk.Frame(inner)
        self.grade.pack(fill="both", expand=True)
        self.grade.columnconfigure(0, weight=1, uniform="g")
        self.grade.columnconfigure(1, weight=1, uniform="g")
        self.figs = {}          # criados só quando a aba é aberta pela primeira vez
        self._assinaturas = {}  # dados já desenhados em cada gráfico
        self._fila, self._job = [], None
        self._cards = []

    def _criar_graficos(self):
        for i, (chave, titulo) in enumerate(GRAFICOS):
            lf = ttk.Labelframe(self.grade, text=titulo, padding=4)
            lf.grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
            fig = Figure(figsize=(5.2, 3.0), dpi=100)
            caixa = ttk.Frame(lf, height=310)  # altura fixa: evita o gráfico crescer indefinidamente
            caixa.pack(fill="x")
            caixa.pack_propagate(False)
            canvas = FigureCanvasTkAgg(fig, master=caixa)
            canvas.get_tk_widget().pack(fill="both", expand=True)
            self.figs[chave] = (fig, canvas)

    def retema(self):
        self.scroll.retema()
        self._assinaturas.clear()
        for w in self.cartoes.winfo_children():
            w.destroy()
        self._cards = []

    def _alternar_checklist(self):
        models.cfg_set("metricas_checklist", "1" if self.com_checklist.get() else "0")
        self.atualizar()

    # ----------------------------------------------------------------- dados
    def atualizar(self):
        try:
            de, ate = self.periodo.get_range()
        except ValueError as e:
            messagebox.showwarning("Período inválido", str(e), parent=self.winfo_toplevel())
            return
        self.dados = m = metricas.calcular(de, ate, GRANS[self.gran.get()])
        self._cartoes(m)
        if not self.figs:
            self._criar_graficos()
        self._graficos(m)

    def _cartoes(self, m):
        c = cores()
        pct = m["pct_prazo"]
        lista = [
            (str(m["recebidas"]), "Recebidas no período" + (f" (com {m['itens_recebidos']} itens de checklist)"
             if m["checklist_incluido"] and m["itens_recebidos"] else ""), c.primary),
            (str(m["abertas"]), "Abertas (aguardando)", "#0d6efd"),
            (str(m["em_analise"]), "Em análise", "#e69500"),
            (str(m["concluidas"]), "Concluídas no período" + (f" (com {m['itens_concluidos']} itens de checklist)"
             if m["checklist_incluido"] and m["itens_concluidos"] else ""), c.success),
            (fmt_dur(m["tempo_analise"]) if m["tempo_analise"] is not None else "—",
             "Tempo médio até iniciar análise", c.info),
            (fmt_dur(m["tempo_resolucao"]) if m["tempo_resolucao"] is not None else "—",
             "Tempo médio de resolução", c.info),
            (f"{pct:.0f}%" if pct is not None else "—",
             f"Resolvidas no prazo ({m['sla_dentro']}/{m['sla_total']})",
             c.success if pct is None or pct >= 80 else (c.warning if pct >= 50 else c.danger)),
            (str(m["atrasadas"]), f"Atrasadas agora  (+{m['vencendo']} perto de vencer)",
             c.danger if m["atrasadas"] else c.success),
        ]
        cor_estado = {"Em pausa": "#e69500", "Visita externa": "#8250df", "Offline": "#6c757d"}
        for nome, (seg, vezes) in m["tempo_estados"].items():
            lista.append((fmt_dur(seg) if seg else "—", f"{models.ROTULO_TEMPO_ESTADO[nome]} ({vezes}x)", cor_estado[nome]))
        total, feitos = m["itens_recebidos"], m["itens_feitos"]
        lista.append((f"{feitos}/{total}" if total else "—",
                      "Itens de checklist feitos" + (f" ({feitos / total * 100:.0f}%)" if total else ""),
                      c.success if total and feitos == total else c.info))
        if not self._cards:  # cria uma vez; depois só troca os textos
            for i in range(len(lista)):
                self.cartoes.columnconfigure(i % 4, weight=1, uniform="c")
                f = tk.Frame(self.cartoes, bg=c.inputbg, highlightbackground=c.border, highlightthickness=1)
                f.grid(row=i // 4, column=i % 4, sticky="nsew", padx=4, pady=4)
                barra = tk.Frame(f, height=4)
                barra.pack(fill="x")
                v = tk.Label(f, font=(FONTE, 20, "bold"), bg=c.inputbg)
                v.pack(pady=(8, 0))
                r = tk.Label(f, font=(FONTE, 9), bg=c.inputbg, fg=c.inputfg, wraplength=230)
                r.pack(pady=(0, 8), padx=6)
                self._cards.append((barra, v, r))
        for (barra, v, r), (valor, rotulo, cor) in zip(self._cards, lista):
            barra.configure(bg=cor)
            v.configure(text=valor, fg=cor)
            r.configure(text=rotulo)

    # -------------------------------------------------------------- gráficos
    def _eixo(self, chave):
        c = cores()
        fig, canvas = self.figs[chave]
        fig.clear()
        fig.patch.set_facecolor(c.bg)
        ax = fig.add_subplot(111)
        # margens fixas (o ajuste automático do matplotlib é bem mais lento)
        if chave in ("solicitante", "categoria", "causas"):
            fig.subplots_adjust(left=0.30, right=0.95, top=0.97, bottom=0.10)
        elif chave == "serie":
            fig.subplots_adjust(left=0.09, right=0.97, top=0.95, bottom=0.20)
        else:
            fig.subplots_adjust(left=0.11, right=0.97, top=0.94, bottom=0.11)
        ax.set_facecolor(c.bg)
        ax.tick_params(colors=c.fg, labelsize=8)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)
        for lado in ("left", "bottom"):
            ax.spines[lado].set_color(c.border)
        return fig, canvas, ax, c

    @staticmethod
    def _vazio(ax, c):
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        ax.text(0.5, 0.5, "Sem dados no período", ha="center", va="center", color=c.fg, fontsize=10,
                transform=ax.transAxes)

    def _barh(self, chave, dados, cor):
        fig, canvas, ax, c = self._eixo(chave)
        if not dados or not any(v for _, v in dados):
            self._vazio(ax, c)
        else:
            dados = list(reversed(dados))
            rot, val = [_cortar(k) for k, _ in dados], [v for _, v in dados]
            barras = ax.barh(rot, val, color=cor)
            ax.bar_label(barras, padding=3, color=c.fg, fontsize=8)
            ax.set_xlim(0, max(val) * 1.15)
            ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        canvas.draw_idle()

    def _graficos(self, m):
        """Enfileira apenas os gráficos cujos dados mudaram e desenha um por vez, sem travar a janela."""
        c = cores()
        tarefas = {
            "solicitante": (m["por_solicitante"], lambda: self._barh("solicitante", m["por_solicitante"], c.primary)),
            "categoria": (m["por_categoria"], lambda: self._barh("categoria", m["por_categoria"], c.info)),
            "prioridade": (m["por_prioridade"], lambda: self._g_prioridade(m)),
            "serie": (m["serie"], lambda: self._g_serie(m)),
            "causas": (m["causas"], lambda: self._barh("causas", m["causas"], c.warning)),
            "sla": (m["sla_por_prioridade"], lambda: self._g_sla(m)),
        }
        self._fila = [(k, repr(dados), fn) for k, (dados, fn) in tarefas.items()
                      if self._assinaturas.get(k) != repr(dados)]
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if self._fila:
            self._job = self.after(15, self._desenhar_proximo)

    def _desenhar_proximo(self):
        self._job = None
        if not self._fila:
            return
        chave, assinatura, desenhar = self._fila.pop(0)
        desenhar()
        self._assinaturas[chave] = assinatura
        if self._fila:
            self._job = self.after(15, self._desenhar_proximo)

    def _g_prioridade(self, m):
        fig, canvas, ax, c = self._eixo("prioridade")
        if not m["recebidas"]:
            self._vazio(ax, c)
        else:
            nomes = [p for p, _ in m["por_prioridade"]]
            vals = [v for _, v in m["por_prioridade"]]
            barras = ax.bar(nomes, vals, color=[COR_PRIORIDADE[p] for p in nomes])
            ax.bar_label(barras, padding=2, color=c.fg, fontsize=9)
            ax.set_ylim(0, max(vals) * 1.18)
            ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        canvas.draw_idle()

    def _g_serie(self, m):
        fig, canvas, ax, c = self._eixo("serie")
        s = m["serie"]
        if not s["rotulos"] or not (sum(s["abertas"]) or sum(s["concluidas"])):
            self._vazio(ax, c)
        else:
            x = list(range(len(s["rotulos"])))
            marca = "o" if len(x) <= 31 else None
            ax.plot(x, s["abertas"], color="#0d6efd", marker=marca, markersize=4, label="Abertas")
            ax.plot(x, s["concluidas"], color="#198754", marker=marca, markersize=4, label="Concluídas")
            passo = max(1, math.ceil(len(x) / 9))
            ax.set_xticks(x[::passo])
            ax.set_xticklabels(s["rotulos"][::passo], rotation=35, ha="right")
            ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
            ax.set_ylim(bottom=0)
            ax.grid(axis="y", color=c.border, alpha=0.5)
            leg = ax.legend(fontsize=8, frameon=False)
            for t in leg.get_texts():
                t.set_color(c.fg)
        canvas.draw_idle()

    def _g_sla(self, m):
        fig, canvas, ax, c = self._eixo("sla")
        sp = m["sla_por_prioridade"]
        if not m["sla_total"]:
            self._vazio(ax, c)
        else:
            nomes = models.PRIORIDADES
            pcts = [(sp[p][0] / sp[p][1] * 100) if sp[p][1] else 0 for p in nomes]
            barras = ax.bar(nomes, pcts, color=[COR_PRIORIDADE[p] for p in nomes])
            ax.set_ylim(0, 118)
            ax.set_yticks([0, 25, 50, 75, 100])
            ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
            ax.grid(axis="y", color=c.border, alpha=0.5)
            for b, p in zip(barras, nomes):
                dentro, tot = sp[p]
                txt = f"{dentro}/{tot}" if tot else "sem dados"
                ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 2, txt, ha="center", color=c.fg, fontsize=8)
        canvas.draw_idle()

    # ----------------------------------------------------------- exportação
    def exportar(self):
        self.atualizar()
        m = self.dados
        if not m:
            return
        destino = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title="Exportar métricas", defaultextension=".xlsx",
            initialfile=f"metricas_{datetime.now():%Y-%m-%d}.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not destino:
            return
        try:
            relatorios.exportar_excel(destino, sorted(m["demandas_periodo"], key=lambda d: d["aberta_em"]), m)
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
