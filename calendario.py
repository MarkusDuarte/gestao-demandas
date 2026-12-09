"""Contagem de tempo ignorando dias não trabalhados (dias da semana e feriados).

Um calendário é a tupla (dias_da_semana_sem_trabalho, datas_de_feriado[, paradas]), com 0 = segunda
... 6 = domingo. `paradas` são intervalos (inicio, fim) com o relógio parado (visita externa/offline).
O dia não trabalhado é descontado por inteiro (00:00 às 24:00).
"""
from datetime import date, datetime, time, timedelta

DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def dia_util(d: date, cal) -> bool:
    folgas, feriados = cal[0], cal[1]
    return d.weekday() not in folgas and d not in feriados


def _virada(dt: datetime) -> datetime:
    return datetime.combine(dt.date() + timedelta(days=1), time.min)


def segundos_dias_uteis(inicio: datetime, fim: datetime, cal) -> float:
    """Segundos entre inicio e fim que caem em dias trabalhados (sem descontar paradas)."""
    total, atual = 0.0, inicio
    while atual < fim:
        prox = min(_virada(atual), fim)
        if dia_util(atual.date(), cal):
            total += (prox - atual).total_seconds()
        atual = prox
    return total


def _somar_dias_uteis(inicio: datetime, segundos: float, cal) -> datetime:
    if len(cal[0]) >= 7:  # sem nenhum dia útil: evita laço infinito
        return inicio + timedelta(seconds=segundos)
    atual = inicio
    while True:
        prox = _virada(atual)
        if dia_util(atual.date(), cal):
            disponivel = (prox - atual).total_seconds()
            if segundos <= disponivel:
                return atual + timedelta(seconds=segundos)
            segundos -= disponivel
        atual = prox


def _paradas(cal) -> list:
    """Intervalos (inicio, fim) em que o relógio ficou parado, em ordem e sem sobreposição."""
    return cal[2] if len(cal) > 2 else []


def segundos_uteis(inicio: datetime, fim: datetime, cal) -> float:
    """Tempo que conta: dias trabalhados, descontando as paradas do relógio."""
    total = segundos_dias_uteis(inicio, fim, cal)
    for p0, p1 in _paradas(cal):
        if p0 >= fim:
            break
        if p1 <= inicio:
            continue
        a, b = max(inicio, p0), min(fim, p1)
        if a < b:
            total -= segundos_dias_uteis(a, b, cal)
    return max(0.0, total)


def somar_uteis(inicio: datetime, segundos: float, cal) -> datetime:
    """Data/hora em que se completam `segundos` de tempo que conta, a partir de `inicio`."""
    atual = inicio
    for p0, p1 in _paradas(cal):
        if p1 <= atual:
            continue
        disponivel = segundos_dias_uteis(atual, p0, cal) if p0 > atual else 0.0
        if p0 > atual and segundos <= disponivel:
            break
        segundos -= disponivel
        atual = p1
    return _somar_dias_uteis(atual, segundos, cal)
