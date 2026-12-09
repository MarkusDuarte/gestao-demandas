"""Diálogo para importar mensagens do WhatsApp e transformá-las em uma nova demanda."""
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk

import models
import whatsapp
from utils import fmt_dt
from telas.widgets import Dialogo, criar_texto

TODOS = "Todos os remetentes"


class ImportarWhatsAppDialog(Dialogo):
    def __init__(self, master):
        super().__init__(master, "Importar do WhatsApp", 840, 680)
        self.prefill = None
        self.marcadas = 0
        self.msgs, self.visiveis = [], []
        corpo = ttk.Frame(self, padding=(14, 12, 14, 0))
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="1) Cole a mensagem (ou várias) copiada do WhatsApp, ou abra uma conversa exportada "
                  "(.txt / .zip).", wraplength=780).pack(anchor="w")
        f, self.txt = criar_texto(corpo, 7)
        f.pack(fill="x", pady=6)
        barra = ttk.Frame(corpo)
        barra.pack(fill="x")
        ttk.Button(barra, text="Colar da área de transferência", bootstyle="secondary-outline",
                   command=self.colar).pack(side="left")
        ttk.Button(barra, text="Abrir conversa exportada…", bootstyle="secondary-outline",
                   command=self.abrir).pack(side="left", padx=6)
        ttk.Button(barra, text="Analisar", bootstyle="primary", command=self.analisar).pack(side="right")

        ttk.Label(corpo, text="2) Escolha as mensagens que formam a demanda (Ctrl/Shift para várias).").pack(
            anchor="w", pady=(12, 4))
        filtro = ttk.Frame(corpo)
        filtro.pack(fill="x", pady=(0, 4))
        self.remet = ttk.Combobox(filtro, state="readonly", width=34, values=[TODOS])
        self.remet.set(TODOS)
        self.remet.pack(side="left")
        self.remet.bind("<<ComboboxSelected>>", lambda e: self._listar())
        ttk.Button(filtro, text="Selecionar todas", bootstyle="link", command=self._todas).pack(side="left", padx=8)
        ttk.Label(filtro, text="A partir de:").pack(side="left", padx=(16, 4))
        ult = models.ultima_importada()
        self.desde = tk.StringVar(value=ult.strftime("%d/%m/%Y %H:%M") if ult else "")
        e = ttk.Entry(filtro, textvariable=self.desde, width=17, justify="center")
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self._listar())
        e.bind("<FocusOut>", lambda ev: self._listar())
        self.ocultar = tk.BooleanVar(value=True)
        ttk.Checkbutton(filtro, text="Ocultar já tratadas", variable=self.ocultar,
                        command=self._listar).pack(side="left", padx=10)
        self.info = ttk.Label(filtro, text="", bootstyle="secondary")
        self.info.pack(side="right")
        quadro = ttk.Frame(corpo)
        quadro.pack(fill="both", expand=True)
        self.lb = tk.Listbox(quadro, selectmode="extended", activestyle="none", exportselection=False,
                             font=("Segoe UI", 10), borderwidth=1)
        sb = ttk.Scrollbar(quadro, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lb.pack(fill="both", expand=True)

        rod = ttk.Frame(self, padding=(14, 8))
        rod.pack(side="bottom", fill="x")
        ttk.Button(rod, text="Usar selecionadas e criar demanda", bootstyle="success",
                   command=self.usar).pack(side="right")
        ttk.Button(rod, text="Marcar selecionadas como já tratadas", bootstyle="warning-outline",
                   command=self.marcar).pack(side="left")
        ttk.Button(rod, text="Cancelar", bootstyle="secondary-outline", command=self.destroy).pack(side="right", padx=8)
        self.txt.focus_set()
        self.after(100, self._auto_colar)

    def _auto_colar(self):
        """Se a área de transferência já tem texto, sugere colá-lo."""
        try:
            t = self.clipboard_get()
        except tk.TclError:
            return
        if t and t.strip() and not self.txt.get("1.0", "end").strip():
            self.txt.insert("1.0", t.strip())
            self.analisar()

    def colar(self):
        try:
            t = self.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("Colar", "A área de transferência não tem texto.", parent=self)
            return
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", t)
        self.analisar()

    def abrir(self):
        arq = filedialog.askopenfilename(parent=self, title="Conversa exportada do WhatsApp",
                                         filetypes=[("Conversa do WhatsApp", "*.txt *.zip"), ("Todos", "*.*")])
        if not arq:
            return
        try:
            self.msgs = whatsapp.ler_arquivo(arq)
        except Exception as e:
            messagebox.showerror("Importar", f"Não foi possível ler o arquivo.\n\n{e}", parent=self)
            return
        self.txt.delete("1.0", "end")
        self._depois_de_ler()

    def analisar(self):
        texto = self.txt.get("1.0", "end").strip()
        if not texto:
            messagebox.showwarning("Importar", "Cole uma mensagem ou abra uma conversa exportada.", parent=self)
            return
        self.msgs = whatsapp.interpretar(texto)
        self._depois_de_ler()

    def _depois_de_ler(self):
        autores = sorted({m["autor"] for m in self.msgs if m["autor"]})
        self.remet.configure(values=[TODOS] + autores)
        self.remet.set(TODOS)
        self._listar()
        self._todas()

    def _listar(self):
        alvo = self.remet.get()
        desde = None
        if self.desde.get().strip():
            try:
                desde = datetime.strptime(self.desde.get().strip(), "%d/%m/%Y %H:%M")
            except ValueError:
                self.info.configure(text="⚠ 'A partir de' deve ser dd/mm/aaaa hh:mm", bootstyle="danger")
                return
        feitas = models.hashes_importados() if self.ocultar.get() else set()
        self.visiveis = [m for m in self.msgs
                         if (alvo == TODOS or m["autor"] == alvo)
                         and not (desde and m["quando"] and m["quando"] <= desde)
                         and whatsapp.hash_msg(m) not in feitas]
        self.info.configure(bootstyle="secondary")
        self.lb.delete(0, "end")
        for m in self.visiveis:
            quando = m["quando"].strftime("%d/%m %H:%M") if m["quando"] else "—"
            texto = (m["texto"] or "").replace("\n", " ⏎ ")
            extra = f"  [📷 {len(m['imagens'])}]" if m["imagens"] else ""
            self.lb.insert("end", f"{quando}  {m['autor'] or '(texto colado)'}: {texto[:150]}{extra}")
        self.info.configure(text=f"{len(self.visiveis)} de {len(self.msgs)} mensagem(ns)")

    def _todas(self):
        self.lb.selection_set(0, "end")

    def marcar(self):
        sel = [self.visiveis[i] for i in self.lb.curselection()]
        if not sel:
            messagebox.showwarning("Importar", "Selecione as mensagens que já foram resolvidas.", parent=self)
            return
        models.marcar_importadas(sel)
        self.marcadas += len(sel)
        self._listar()
        self._todas()

    def usar(self):
        sel = [self.visiveis[i] for i in self.lb.curselection()]
        if not sel:
            messagebox.showwarning("Importar", "Selecione ao menos uma mensagem.", parent=self)
            return
        self.prefill = whatsapp.montar_prefill(sel, models.listar_solicitantes(apenas_ativos=True))
        self.destroy()
