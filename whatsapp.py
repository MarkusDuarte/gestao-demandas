"""Leitura de conversas do WhatsApp (texto copiado ou exportação .txt/.zip) para pré-preencher demandas."""
import atexit
import hashlib
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from utils import normalizar

# "24/11/2026 10:32 - Maria: texto"  |  "[24/11/2026 10:32:05] Maria: texto"  |  "24/11/26, 10:32 - Maria: texto"
_RE_A = re.compile(r"^‎?\[?(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2})(?::\d{2})?\]?\s*-?\s*([^:\[\]]+?):\s(.*)$")
# "[10:32, 24/11/2026] Maria: texto"  (cópia direta do WhatsApp Web)
_RE_B = re.compile(r"^‎?\[(\d{1,2}:\d{2})(?::\d{2})?,\s*(\d{1,2}/\d{1,2}/\d{2,4})\]\s*([^:]+?):\s(.*)$")
_RE_DATA_INICIO = re.compile(r"^‎?\[?\d{1,2}/\d{1,2}/\d{2,4}")
_RE_ARQ = re.compile(r"([\w\-. ()]+\.(?:jpe?g|png|webp|gif|bmp))", re.I)

_TMP = None


def _data(d, h):
    dia, mes, ano = d.split("/")
    ano = int(ano) + (2000 if int(ano) < 100 else 0)
    try:
        return datetime.strptime(f"{int(dia):02d}/{int(mes):02d}/{ano} {h}", "%d/%m/%Y %H:%M")
    except ValueError:
        return None


def interpretar(texto: str, pasta_midia: Path = None) -> list:
    """Divide o texto em mensagens: [{quando, autor, texto, imagens}]. Sem formato reconhecido -> 1 mensagem."""
    msgs, atual = [], None
    for linha in texto.replace("\r", "").split("\n"):
        m = _RE_A.match(linha)
        quando = autor = corpo = None
        if m:
            quando, autor, corpo = _data(m[1], m[2]), m[3].strip(), m[4]
        else:
            m = _RE_B.match(linha)
            if m:
                quando, autor, corpo = _data(m[2], m[1]), m[3].strip(), m[4]
        if autor is not None:
            atual = {"quando": quando, "autor": autor, "texto": corpo, "imagens": []}
            msgs.append(atual)
        elif _RE_DATA_INICIO.match(linha):
            atual = None  # mensagem de sistema (sem autor)
        elif atual is not None:
            atual["texto"] += "\n" + linha
    for m in msgs:
        m["texto"] = m["texto"].strip()
        if pasta_midia and re.search(r"anexad|attached", m["texto"], re.I):
            for nome in _RE_ARQ.findall(m["texto"]):
                p = pasta_midia / nome.strip()
                if p.exists():
                    m["imagens"].append(str(p))
                    # remove a linha "IMG-1.jpg (arquivo anexado)", mantendo a legenda
                    m["texto"] = re.sub(r"[^\n]*" + re.escape(nome.strip()) + r"[^\n]*\n?", "", m["texto"]).strip()
    msgs = [m for m in msgs if m["texto"] or m["imagens"]]
    if not msgs and texto.strip():
        msgs = [{"quando": None, "autor": "", "texto": texto.strip(), "imagens": []}]
    return msgs


def hash_msg(m: dict) -> str:
    """Identificador estável da mensagem (data/hora + autor + texto)."""
    base = f"{m['quando']:%Y%m%d%H%M}|{m['autor']}|{m['texto']}" if m["quando"] else f"|{m['autor']}|{m['texto']}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def ler_arquivo(caminho) -> list:
    """Lê uma exportação do WhatsApp (.txt, ou .zip com o .txt e as mídias)."""
    global _TMP
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".zip":
        if _TMP is None:
            _TMP = tempfile.mkdtemp(prefix="wa_")
            atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
        destino = Path(tempfile.mkdtemp(dir=_TMP))
        with zipfile.ZipFile(caminho) as z:
            for info in z.infolist():  # extrai só nomes simples (evita caminhos maliciosos)
                nome = Path(info.filename).name
                if nome and not info.is_dir():
                    (destino / nome).write_bytes(z.read(info))
        txts = sorted(destino.glob("*.txt"))
        if not txts:
            raise ValueError("O arquivo .zip não contém uma conversa (.txt).")
        return interpretar(txts[0].read_text(encoding="utf-8-sig", errors="replace"), destino)
    texto = caminho.read_bytes()
    try:
        texto = texto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = texto.decode("cp1252", errors="replace")
    return interpretar(texto, caminho.parent)


def achar_solicitante(autor: str, solicitantes: list):
    """Id do solicitante cujo nome casa com o autor (exato ou único por contenção); senão None."""
    a = normalizar(autor)
    if not a:
        return None
    for s in solicitantes:
        if normalizar(s["nome"]) == a:
            return s["id"]
    cands = [s for s in solicitantes if normalizar(s["nome"]) in a or a in normalizar(s["nome"])]
    return cands[0]["id"] if len(cands) == 1 else None


def montar_prefill(selecionadas: list, solicitantes: list) -> dict:
    """Combina as mensagens escolhidas em título, descrição, solicitante, abertura e imagens."""
    autores = {m["autor"] for m in selecionadas}
    if len(autores) == 1:
        corpo = "\n".join(m["texto"] for m in selecionadas if m["texto"])
    else:
        corpo = "\n".join(
            (f"[{m['quando']:%H:%M}] " if m["quando"] else "") + (f"{m['autor']}: " if m["autor"] else "") + m["texto"]
            for m in selecionadas if m["texto"])
    primeira = next((m for m in selecionadas if m["texto"]), selecionadas[0])
    titulo = re.sub(r"\s+", " ", primeira["texto"].split("\n")[0]).strip()
    titulo = titulo if len(titulo) <= 80 else titulo[:77] + "..."
    datados = [m["quando"] for m in selecionadas if m["quando"]]
    autor = selecionadas[0]["autor"]
    origem = "Origem: WhatsApp" + (f" — {autor}" if autor else "") + \
             (f", {min(datados):%d/%m/%Y %H:%M}" if datados else "")
    return {
        "titulo": titulo,
        "descricao": (corpo + "\n\n" + origem).strip(),
        "autor": autor,
        "solicitante_id": achar_solicitante(autor, solicitantes),
        "aberta_em": min(datados) if datados and min(datados) <= datetime.now() else None,
        "imagens": [i for m in selecionadas for i in m["imagens"]],
        "mensagens": selecionadas,
    }
