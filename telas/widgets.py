"""Componentes reutilizáveis: diálogo base, rolagem, busca com autocompletar,
seletor de imagens (anexar / Ctrl+V), miniaturas, barra de período e cores."""
import math
from functools import lru_cache
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk
from PIL import Image, ImageGrab, ImageOps, ImageTk

import anexos
from utils import abrir_arquivo, parse_data_br

EXT_IMG = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
FONTE = "Segoe UI"


# ------------------------------------------------------------------ cores
def cores():
    return ttk.Style().colors


def tema_escuro() -> bool:
    return ttk.Style().theme.type == "dark"


COR_PRIORIDADE = {"Baixa": "#6c757d", "Média": "#0d6efd", "Alta": "#fd7e14", "Urgente": "#dc3545"}
COR_STATUS = {"Aberto": "#0d6efd", "Em análise": "#e69500", "Concluído": "#198754"}


def fundo_status(status: str) -> str:
    claro = {"Aberto": "#e6f0ff", "Em análise": "#fff3d1", "Concluído": "#e1f4e6"}
    escuro = {"Aberto": "#1c3350", "Em análise": "#4b3d12", "Concluído": "#1b3d25"}
    return (escuro if tema_escuro() else claro)[status]


COR_SLA = {"atrasada": "#dc3545", "estourado": "#dc3545", "vencendo": "#e67e00",
           "ok": "#198754", "cumprido": "#198754"}


# --------------------------------------------------------------- imagens
def carregar_imagem(caminho) -> Image.Image:
    im = Image.open(caminho)
    im = ImageOps.exif_transpose(im)
    im.load()
    return im


def criar_thumb(img: Image.Image, lado: int) -> ImageTk.PhotoImage:
    im = img.copy()
    im.thumbnail((lado, lado))
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    return ImageTk.PhotoImage(im)


@lru_cache(maxsize=300)
def _thumb_em_cache(caminho: str, modificado: float, lado: int) -> Image.Image:
    """Miniatura reduzida guardada em memória (não relê a imagem grande a cada atualização)."""
    im = carregar_imagem(caminho)
    im.thumbnail((lado, lado))
    return im


def abrir_visualizador(master, img=None, caminho=None, titulo="Imagem") -> None:
    try:
        if img is None:
            img = carregar_imagem(caminho)
    except Exception as e:
        messagebox.showerror("Imagem", f"Não foi possível abrir a imagem.\n\n{e}", parent=master)
        return
    c = cores()
    win = tk.Toplevel(master)
    win.title(titulo)
    win.configure(bg=c.bg)
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    im = img.copy()
    im.thumbnail((int(sw * 0.8), int(sh * 0.78)))
    foto = ImageTk.PhotoImage(im.convert("RGBA"))
    lbl = tk.Label(win, image=foto, bg=c.bg)
    lbl.image = foto
    lbl.pack(padx=8, pady=8)
    barra = ttk.Frame(win)
    barra.pack(pady=(0, 8))
    if caminho:
        ttk.Button(barra, text="Abrir no programa padrão", bootstyle="secondary-outline",
                   command=lambda: abrir_arquivo(caminho)).pack(side="left", padx=4)
    ttk.Button(barra, text="Fechar", command=win.destroy).pack(side="left", padx=4)
    win.bind("<Escape>", lambda e: win.destroy())
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    win.geometry(f"+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 20)}")
    win.focus_set()


# ------------------------------------------------------------ diálogo base
class Dialogo(tk.Toplevel):
    """Janela modal centralizada; Esc fecha."""

    def __init__(self, master, titulo, largura=600, altura=400, redimensionavel=True):
        super().__init__(master)
        self.title(titulo)
        self.configure(bg=cores().bg)
        self.transient(master.winfo_toplevel())
        self.resizable(redimensionavel, redimensionavel)
        self.minsize(min(largura, 420), min(altura, 300))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        largura, altura = min(largura, sw - 60), min(altura, sh - 100)
        pai = master.winfo_toplevel()
        x = pai.winfo_rootx() + (pai.winfo_width() - largura) // 2
        y = pai.winfo_rooty() + (pai.winfo_height() - altura) // 2
        self.geometry(f"{largura}x{altura}+{max(0, x)}+{max(0, y)}")
        self.bind("<Escape>", lambda e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(50, self._travar)

    def _travar(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass


def aviso_validacao(parent, mensagem, titulo="Campos obrigatórios") -> None:
    messagebox.showwarning(titulo, mensagem, parent=parent)


# ----------------------------------------------------------------- rolagem
def _dentro(widget, ancestral) -> bool:
    while widget is not None:
        if widget == ancestral:
            return True
        widget = widget.master
    return False


class ScrollFrame(ttk.Frame):
    """Frame com rolagem vertical e suporte à roda do mouse. Use .inner como contêiner."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=cores().bg)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.bind("<Enter>", self._entrar)
        self.bind("<Leave>", self._sair)

    def retema(self):
        self.canvas.configure(bg=cores().bg)

    def _entrar(self, _e=None):
        self.canvas.bind_all("<MouseWheel>", self._roda)

    def _sair(self, _e=None):
        x, y = self.winfo_pointerxy()
        if _dentro(self.winfo_containing(x, y), self):
            return
        self.canvas.unbind_all("<MouseWheel>")

    def _roda(self, e):
        bbox = self.canvas.bbox("all")
        if bbox and (bbox[3] - bbox[1]) > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def limpar(self):
        for w in self.inner.winfo_children():
            w.destroy()

    def ao_topo(self):
        self.canvas.yview_moveto(0)


class TextoLeitura(tk.Text):
    """Texto somente leitura (selecionável/copiável) com altura automática."""

    def __init__(self, master, texto, largura_chars=100, **kw):
        c = cores()
        linhas = sum(max(1, math.ceil(len(l) / largura_chars)) for l in (texto or "").split("\n"))
        super().__init__(master, wrap="word", height=max(1, min(linhas, 25)), borderwidth=0,
                         highlightthickness=0, relief="flat", bg=c.bg, fg=c.fg, font=(FONTE, 10),
                         padx=0, pady=2, **kw)
        self.insert("1.0", texto or "")
        self.configure(state="disabled", cursor="arrow")
        self.bind("<Button-1>", lambda e: self.focus_set())


def criar_texto(master, altura=6):
    """Text de entrada com barra de rolagem; retorna (frame, text)."""
    c = cores()
    f = ttk.Frame(master)
    t = tk.Text(f, height=altura, wrap="word", font=(FONTE, 10), undo=True, padx=6, pady=4,
                bg=c.inputbg, fg=c.inputfg, insertbackground=c.inputfg, relief="solid",
                borderwidth=1, highlightthickness=0)
    sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    t.pack(side="left", fill="both", expand=True)
    return f, t


# ------------------------------------------------- busca com autocompletar
class SearchSelect(ttk.Frame):
    """Campo de texto com lista filtrável (autocompletar). Guarda o id do item escolhido."""

    def __init__(self, master, on_change=None, width=34):
        super().__init__(master)
        self.on_change = on_change
        self.itens = []          # [(id, rótulo)]
        self.sel_id = None
        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, width=width)
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(self, text="▾", width=2, bootstyle="secondary-outline", takefocus=False,
                   command=self._alternar).pack(side="left", padx=(2, 0))
        self.popup = self.lb = None
        self._visiveis = []
        e = self.entry
        e.bind("<KeyRelease>", self._tecla_solta)
        e.bind("<Down>", lambda ev: self._mover(1))
        e.bind("<Up>", lambda ev: self._mover(-1))
        e.bind("<Return>", self._enter)
        e.bind("<Escape>", self._esc)
        e.bind("<FocusOut>", self._perdeu_foco)
        e.bind("<Button-1>", lambda ev: self.after(10, self._abrir_todos))

    # --- dados
    def set_items(self, itens):
        self.itens = list(itens)
        if self.sel_id is not None and self.sel_id not in [i for i, _ in self.itens]:
            self.limpar()

    def get_id(self):
        self._resolver_texto()
        return self.sel_id

    def set_id(self, id_):
        for i, r in self.itens:
            if i == id_:
                self.sel_id = i
                self.var.set(r)
                return

    def limpar(self):
        self.sel_id = None
        self.var.set("")

    def focus_entry(self):
        self.entry.focus_set()

    def _resolver_texto(self):
        txt = self.var.get().strip().lower()
        self.sel_id = None
        if txt:
            for i, r in self.itens:
                if r.lower() == txt:
                    self.sel_id = i
                    break

    # --- popup
    def _alternar(self):
        if self.popup:
            self._fechar()
        else:
            self.entry.focus_set()
            self._abrir_todos()

    def _abrir_todos(self):
        self._mostrar(self.itens)

    def _filtrar(self):
        t = self.var.get().strip().lower()
        return [(i, r) for i, r in self.itens if t in r.lower()] if t else list(self.itens)

    def _mostrar(self, lista):
        self._visiveis = lista
        if not lista:
            self._fechar()
            return
        c = cores()
        if not self.popup:
            self.popup = tk.Toplevel(self)
            self.popup.overrideredirect(True)
            self.popup.attributes("-topmost", True)
            fr = tk.Frame(self.popup, bg=c.border, padx=1, pady=1)
            fr.pack(fill="both", expand=True)
            self.lb = tk.Listbox(fr, activestyle="none", exportselection=False, font=(FONTE, 10),
                                 bg=c.inputbg, fg=c.inputfg, selectbackground=c.primary,
                                 selectforeground="#ffffff", borderwidth=0, highlightthickness=0)
            sb = ttk.Scrollbar(fr, orient="vertical", command=self.lb.yview)
            self.lb.configure(yscrollcommand=sb.set)
            self.lb.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            self.lb.bind("<Button-1>", self._clique)
        self.lb.delete(0, "end")
        for _, r in lista:
            self.lb.insert("end", r)
        self.lb.configure(height=min(len(lista), 8))
        self.update_idletasks()
        x, y = self.entry.winfo_rootx(), self.entry.winfo_rooty() + self.entry.winfo_height()
        self.popup.geometry(f"{self.winfo_width()}x{self.lb.winfo_reqheight() + 2}+{x}+{y}")
        self.lb.selection_clear(0, "end")

    def _fechar(self):
        if self.popup:
            self.popup.destroy()
            self.popup = self.lb = None

    def _clique(self, ev):
        idx = self.lb.nearest(ev.y)
        self._escolher(idx)
        return "break"

    def _escolher(self, idx):
        if 0 <= idx < len(self._visiveis):
            i, r = self._visiveis[idx]
            self.sel_id = i
            self.var.set(r)
            self.entry.icursor("end")
            self._fechar()
            if self.on_change:
                self.on_change(i)

    def _mover(self, passo):
        if not self.popup:
            self._mostrar(self._filtrar())
            if not self.popup:
                return "break"
        sel = self.lb.curselection()
        n = (sel[0] + passo) if sel else (0 if passo > 0 else len(self._visiveis) - 1)
        n = max(0, min(len(self._visiveis) - 1, n))
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(n)
        self.lb.see(n)
        return "break"

    def _enter(self, _e):
        if self.popup:
            sel = self.lb.curselection()
            if sel:
                self._escolher(sel[0])
            elif len(self._visiveis) == 1:
                self._escolher(0)
            return "break"

    def _esc(self, _e):
        if self.popup:
            self._fechar()
            return "break"

    def _tecla_solta(self, ev):
        if ev.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Shift_L", "Shift_R", "Control_L",
                         "Control_R", "Left", "Right", "Home", "End"):
            return
        self._resolver_texto()
        self._mostrar(self._filtrar())

    def _perdeu_foco(self, _e):
        self.after(150, self._fechar)
        self._resolver_texto()
        if self.sel_id is None:
            unico = self._filtrar() if self.var.get().strip() else []
            if len(unico) == 1:  # um único candidato: considera escolhido
                self.sel_id, rot = unico[0]
                self.var.set(rot)


# ------------------------------------------------------ seletor de imagens
class ImagePicker(ttk.Labelframe):
    """Anexar várias imagens e/ou colar print (Ctrl+V), com miniaturas clicáveis e remoção."""

    def __init__(self, master, titulo="Imagens (opcional)", lado=84, por_linha=6):
        super().__init__(master, text=titulo, padding=8)
        self.lado, self.por_linha = lado, por_linha
        self.itens = []   # {"tipo","origem"|"img","thumb":PIL}
        self._fotos = []
        barra = ttk.Frame(self)
        barra.pack(fill="x")
        ttk.Button(barra, text="Anexar imagens…", bootstyle="secondary-outline",
                   command=self.anexar).pack(side="left")
        ttk.Button(barra, text="Colar print (Ctrl+V)", bootstyle="secondary-outline",
                   command=lambda: self.colar(True)).pack(side="left", padx=6)
        self.lbl = ttk.Label(barra, text="Nenhuma imagem", bootstyle="secondary")
        self.lbl.pack(side="right")
        self.area = ttk.Frame(self)
        self.area.pack(fill="x", pady=(6, 0))
        self.winfo_toplevel().bind("<Control-v>", self._ctrl_v, add="+")
        self.winfo_toplevel().bind("<Control-V>", self._ctrl_v, add="+")

    def get_items(self):
        return [{k: v for k, v in i.items() if k != "thumb"} for i in self.itens]

    def limpar(self):
        self.itens.clear()
        self._render()

    def anexar(self):
        tipos = [("Imagens", "*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff"), ("Todos", "*.*")]
        arqs = filedialog.askopenfilenames(parent=self.winfo_toplevel(), title="Selecionar imagens",
                                           filetypes=tipos)
        self._adicionar_arquivos(arqs)

    def _adicionar_arquivos(self, arqs):
        falhas = []
        for a in arqs:
            try:
                im = carregar_imagem(a)
                th = im.copy()
                th.thumbnail((self.lado * 2, self.lado * 2))
                self.itens.append({"tipo": "arquivo", "origem": a, "thumb": th})
            except Exception:
                falhas.append(a)
        if falhas:
            messagebox.showwarning("Imagens", "Estes arquivos não são imagens válidas e foram ignorados:\n\n"
                                   + "\n".join(falhas), parent=self.winfo_toplevel())
        self._render()

    def _ctrl_v(self, _e):
        self.colar(False)

    def colar(self, avisar):
        try:
            clip = ImageGrab.grabclipboard()
        except Exception:
            clip = None
        if isinstance(clip, Image.Image):
            th = clip.copy()
            th.thumbnail((self.lado * 2, self.lado * 2))
            self.itens.append({"tipo": "imagem", "img": clip, "thumb": th})
            self._render()
        elif isinstance(clip, list):
            from pathlib import Path
            self._adicionar_arquivos([p for p in clip if Path(p).suffix.lower() in EXT_IMG])
        elif avisar:
            messagebox.showinfo("Colar print", "Não há imagem na área de transferência.\n"
                                "Tire um print (Win+Shift+S ou PrintScreen) e tente novamente.",
                                parent=self.winfo_toplevel())

    def _remover(self, item):
        self.itens.remove(item)
        self._render()

    def _abrir(self, item):
        if item["tipo"] == "imagem":
            abrir_visualizador(self.winfo_toplevel(), img=item["img"], titulo="Imagem colada")
        else:
            abrir_visualizador(self.winfo_toplevel(), caminho=item["origem"])

    def _render(self):
        for w in self.area.winfo_children():
            w.destroy()
        self._fotos = []
        for n, item in enumerate(self.itens):
            cel = ttk.Frame(self.area, padding=3)
            cel.grid(row=n // self.por_linha, column=n % self.por_linha, sticky="n")
            foto = criar_thumb(item["thumb"], self.lado)
            self._fotos.append(foto)
            lb = tk.Label(cel, image=foto, cursor="hand2", bd=1, relief="solid", bg=cores().inputbg)
            lb.pack()
            lb.bind("<Button-1>", lambda e, it=item: self._abrir(it))
            ttk.Button(cel, text="Remover", bootstyle="danger-link", padding=0,
                       command=lambda it=item: self._remover(it)).pack()
        n = len(self.itens)
        self.lbl.configure(text="Nenhuma imagem" if not n else f"{n} imagem(ns) — clique para ampliar")


class Miniaturas(ttk.Frame):
    """Miniaturas somente leitura de imagens já salvas (clique abre em tamanho maior)."""

    def __init__(self, master, caminhos_rel, lado=110, por_linha=6):
        super().__init__(master)
        self._fotos = []
        c = cores()
        for n, rel in enumerate(caminhos_rel):
            p = anexos.caminho_abs(rel)
            cel = ttk.Frame(self, padding=3)
            cel.grid(row=n // por_linha, column=n % por_linha, sticky="n")
            try:
                foto = criar_thumb(_thumb_em_cache(str(p), p.stat().st_mtime, lado), lado)
                self._fotos.append(foto)
                lb = tk.Label(cel, image=foto, cursor="hand2", bd=1, relief="solid", bg=c.inputbg)
                lb.bind("<Button-1>", lambda e, p=p: abrir_visualizador(self.winfo_toplevel(), caminho=p,
                                                                       titulo=p.name))
            except Exception:
                lb = tk.Label(cel, text="(imagem\nindisponível)", fg=c.fg, bg=c.inputbg, width=14, height=5)
            lb.pack()


# ------------------------------------------------------------ período
class PeriodoBar(ttk.Frame):
    PRESETS = ["Todo o período", "Hoje", "Últimos 7 dias", "Últimos 30 dias", "Este mês",
               "Mês anterior", "Este ano", "Personalizado"]

    def __init__(self, master, on_change, padrao="Todo o período"):
        super().__init__(master)
        self.on_change = on_change
        self.preset = tk.StringVar(value=padrao)
        self.de = tk.StringVar()
        self.ate = tk.StringVar()
        ttk.Label(self, text="Período:").pack(side="left")
        cb = ttk.Combobox(self, textvariable=self.preset, values=self.PRESETS, state="readonly", width=15)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._aplicar_preset(True))
        ttk.Label(self, text="de").pack(side="left")
        self.e_de = ttk.Entry(self, textvariable=self.de, width=11, justify="center")
        self.e_de.pack(side="left", padx=3)
        ttk.Label(self, text="até").pack(side="left")
        self.e_ate = ttk.Entry(self, textvariable=self.ate, width=11, justify="center")
        self.e_ate.pack(side="left", padx=3)
        for e in (self.e_de, self.e_ate):
            e.bind("<Return>", self._manual)
            e.bind("<FocusOut>", self._manual)
        self._aplicar_preset(False)

    def _aplicar_preset(self, notificar):
        hoje = datetime.now().date()
        p = self.preset.get()
        de = ate = None
        if p == "Hoje":
            de = ate = hoje
        elif p == "Últimos 7 dias":
            de, ate = hoje - timedelta(days=6), hoje
        elif p == "Últimos 30 dias":
            de, ate = hoje - timedelta(days=29), hoje
        elif p == "Este mês":
            de, ate = hoje.replace(day=1), hoje
        elif p == "Mês anterior":
            ate = hoje.replace(day=1) - timedelta(days=1)
            de = ate.replace(day=1)
        elif p == "Este ano":
            de, ate = hoje.replace(month=1, day=1), hoje
        if p != "Personalizado":
            self.de.set(de.strftime("%d/%m/%Y") if de else "")
            self.ate.set(ate.strftime("%d/%m/%Y") if ate else "")
        if notificar:
            self.on_change()

    def _manual(self, _e=None):
        atual = (self.de.get().strip(), self.ate.get().strip())
        if atual == getattr(self, "_ultimo", None):
            return
        self._ultimo = atual
        self.preset.set("Personalizado")
        try:
            self.get_range()
        except ValueError as e:
            messagebox.showwarning("Período inválido", str(e), parent=self.winfo_toplevel())
            return
        self.on_change()

    def get_range(self):
        """(de, ate) como datetime ou None. ValueError com mensagem clara se inválido."""
        try:
            de = parse_data_br(self.de.get())
        except ValueError:
            raise ValueError("A data inicial deve estar no formato dd/mm/aaaa.")
        try:
            ate = parse_data_br(self.ate.get(), fim_do_dia=True)
        except ValueError:
            raise ValueError("A data final deve estar no formato dd/mm/aaaa.")
        if de and ate and de > ate:
            raise ValueError("A data inicial não pode ser posterior à data final.")
        return de, ate

    def definir(self, preset):
        self.preset.set(preset)
        self._aplicar_preset(False)
