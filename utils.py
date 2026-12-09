"""Funções utilitárias: datas, textos, log e abertura de arquivos."""
import logging
import os
import subprocess
import sys
import unicodedata
from datetime import datetime

FMT_DB = "%Y-%m-%d %H:%M:%S"
FMT_BR = "%d/%m/%Y %H:%M"


def agora_str() -> str:
    return datetime.now().strftime(FMT_DB)


def parse_db(valor):
    """Converte 'YYYY-MM-DD HH:MM:SS' (ou datetime) em datetime. Vazio -> None."""
    if not valor:
        return None
    if isinstance(valor, datetime):
        return valor
    return datetime.strptime(valor, FMT_DB)


def fmt_dt(valor) -> str:
    """Formata no padrão dd/mm/aaaa hh:mm."""
    d = parse_db(valor)
    return d.strftime(FMT_BR) if d else "—"


def fmt_dur(segundos) -> str:
    """Duração legível: '35 min', '2h 05min', '3d 4h'."""
    seg = int(max(0, segundos))
    if seg < 60:
        return "< 1 min"
    m = seg // 60
    if m < 60:
        return f"{m} min"
    h, mm = divmod(m, 60)
    if h < 24:
        return f"{h}h {mm:02d}min"
    d, hh = divmod(h, 24)
    return f"{d}d {hh}h"


def parse_data_br(texto: str, fim_do_dia: bool = False):
    """'dd/mm/aaaa' -> datetime (ValueError se inválido; vazio -> None)."""
    texto = (texto or "").strip()
    if not texto:
        return None
    d = datetime.strptime(texto, "%d/%m/%Y")
    if fim_do_dia:
        d = d.replace(hour=23, minute=59, second=59)
    return d


def normalizar(texto) -> str:
    """Minúsculas e sem acentos, para buscas."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).casefold().strip()


def abrir_arquivo(caminho) -> None:
    """Abre arquivo/pasta com o programa padrão do sistema."""
    caminho = str(caminho)
    if sys.platform.startswith("win"):
        os.startfile(caminho)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", caminho])
    else:
        subprocess.Popen(["xdg-open", caminho])


def configurar_log(pasta) -> None:
    logging.basicConfig(
        filename=str(pasta / "erros.log"),
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(message)s",
        encoding="utf-8",
    )
