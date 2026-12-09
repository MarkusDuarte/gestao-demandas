"""Checklist dentro da descrição: linhas que começam com ☐ (pendente) ou ☑ (feito).

Também são aceitos na digitação/colagem: ⏹️ □ ⬜ [] [ ] (pendente) e ✅ [x] (feito),
com ou sem "-" na frente. Ao salvar, tudo é padronizado para ☐ / ☑.
"""
import re

PENDENTE, FEITO = "☐", "☑"
_RE_ITEM = re.compile(r"^\s*(?:[-*•]\s*)?(☐|⏹️?|□|⬜|\[\s?\]|☑️?|✅|\[[xX]\])\s*(.*)$")


def ler_linha(linha: str):
    """(feito, texto) se a linha for um item de checklist; senão None."""
    m = _RE_ITEM.match(linha)
    if not m:
        return None
    feito = m[1][0] in ("☑", "✅") or m[1].lower() == "[x]"
    return feito, m[2].strip()


def montar_linha(feito: bool, texto: str) -> str:
    return f"{FEITO if feito else PENDENTE} {texto}"


def padronizar(descricao: str) -> str:
    """Padroniza os marcadores e remove itens vazios."""
    saida = []
    for linha in (descricao or "").split("\n"):
        item = ler_linha(linha)
        if item is None:
            saida.append(linha)
        elif item[1]:
            saida.append(montar_linha(*item))
    return "\n".join(saida).strip()


def progresso(descricao: str) -> tuple:
    """(itens feitos, total de itens)."""
    itens = [i for i in map(ler_linha, (descricao or "").split("\n")) if i]
    return sum(i[0] for i in itens), len(itens)


def blocos(descricao: str) -> list:
    """Divide em [("texto", str) | ("item", indice_da_linha, feito, texto)], na ordem."""
    saida, texto = [], []

    def descarregar():
        t = "\n".join(texto).strip("\n")
        if t.strip():
            saida.append(("texto", t))
        texto.clear()

    for n, linha in enumerate((descricao or "").split("\n")):
        item = ler_linha(linha)
        if item is None:
            texto.append(linha)
        else:
            descarregar()
            saida.append(("item", n, item[0], item[1]))
    descarregar()
    return saida


def para_pdf(descricao: str) -> str:
    """A fonte do PDF não tem ☐/☑; usa [ ] e [X]."""
    return "\n".join(linha if (i := ler_linha(linha)) is None else f"{'[X]' if i[0] else '[  ]'} {i[1]}"
                     for linha in (descricao or "").split("\n"))
