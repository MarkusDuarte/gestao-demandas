"""Armazenamento de imagens em anexos/<id_demanda>/ (o banco guarda só o caminho)."""
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from db import ANEXOS_DIR, BASE_DIR


def caminho_abs(relativo: str) -> Path:
    return BASE_DIR / relativo


def salvar_item(item: dict, demanda_id: int, idx: int = 0) -> str:
    """Grava uma imagem na pasta da demanda e devolve o caminho relativo.

    item: {"tipo": "arquivo", "origem": caminho} ou {"tipo": "imagem", "img": PIL.Image}
    """
    pasta = ANEXOS_DIR / str(demanda_id)
    pasta.mkdir(parents=True, exist_ok=True)
    base = f"{datetime.now():%Y%m%d_%H%M%S}_{idx}_{uuid.uuid4().hex[:6]}"
    if item["tipo"] == "arquivo":
        ext = Path(item["origem"]).suffix.lower() or ".png"
        destino = pasta / f"{base}{ext}"
        shutil.copy2(item["origem"], destino)
    else:
        destino = pasta / f"{base}.png"
        img = item["img"]
        if img.mode not in ("RGB", "RGBA", "L", "P"):
            img = img.convert("RGBA")
        img.save(destino, "PNG")
    return destino.relative_to(BASE_DIR).as_posix()


def remover_arquivos(relativos) -> None:
    for rel in relativos:
        try:
            caminho_abs(rel).unlink(missing_ok=True)
        except OSError:
            pass


def remover_pasta_demanda(demanda_id: int) -> None:
    shutil.rmtree(ANEXOS_DIR / str(demanda_id), ignore_errors=True)
