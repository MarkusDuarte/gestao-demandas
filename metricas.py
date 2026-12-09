"""Cálculo dos indicadores do painel de métricas."""
from collections import Counter
from datetime import date, datetime, timedelta

import calendario
import checklist
import db
import models
from utils import normalizar, parse_db

MAX_BUCKETS = 400


def _bucket(d: datetime, gran: str) -> date:
    dia = d.date()
    if gran == "semana":
        return dia - timedelta(days=dia.weekday())
    if gran == "mes":
        return dia.replace(day=1)
    return dia


def _proximo(d: date, gran: str) -> date:
    if gran == "semana":
        return d + timedelta(days=7)
    if gran == "mes":
        return (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return d + timedelta(days=1)


def _rotulo(d: date, gran: str) -> str:
    return d.strftime("%m/%Y") if gran == "mes" else d.strftime("%d/%m")


def _media(valores):
    return sum(valores) / len(valores) if valores else None


def itens_checklist(demandas: list) -> list:
    """Cada caixinha do checklist como uma "mini subdemanda".

    Herda solicitante, categoria, prioridade e abertura da demanda; a conclusão é o momento em que
    a caixa foi marcada (ou, se já nasceu marcada, a conclusão/abertura da demanda).
    """
    marcados = {}
    for r in db.conn().execute("SELECT demanda_id, texto, criado_em FROM eventos "
                               "WHERE tipo='check' AND texto LIKE 'Concluído: %' ORDER BY id"):
        texto = r["texto"][len("Concluído: "):].rsplit("  (", 1)[0]
        marcados[(r["demanda_id"], texto)] = parse_db(r["criado_em"])
    itens = []
    for d in demandas:
        for linha in d["descricao"].split("\n"):
            item = checklist.ler_linha(linha)
            if not item:
                continue
            feito, texto = item
            quando = None
            if feito:
                quando = marcados.get((d["id"], texto)) or d["concluida_dt"] or d["aberta_dt"]
            itens.append({"solicitante": d["solicitante"], "categoria": d["categoria"],
                          "prioridade": d["prioridade"], "aberta_dt": d["aberta_dt"], "concluida_dt": quando,
                          "status": "Concluído" if feito else d["status"], "feito": feito})
    return itens


def contar_checklist() -> bool:
    return models.cfg_get("metricas_checklist", "1") == "1"


def calcular(de: datetime = None, ate: datetime = None, gran: str = "dia") -> dict:
    """Indicadores do período [de, ate]. gran: 'dia' | 'semana' | 'mes'."""
    todas = models.listar_demandas()
    agora = datetime.now()
    cfg = models.sla_config()

    def no_periodo(dt):
        return dt is not None and (de is None or dt >= de) and (ate is None or dt <= ate)

    recebidas = [d for d in todas if no_periodo(d["aberta_dt"])]
    concluidas = [d for d in todas if d["status"] == "Concluído" and no_periodo(d["concluida_dt"])]

    cal = cfg["cal"]
    t_analise = [calendario.segundos_uteis(d["aberta_dt"], d["analise_dt"], cal)
                 for d in recebidas if d["analise_dt"]]
    t_resolucao = [models.tempo_decorrido(d, agora, cal) for d in concluidas]

    # SLA das concluídas no período, por prioridade
    sla_prio = {p: [0, 0] for p in models.PRIORIDADES}  # [dentro, total]
    for d in concluidas:
        info = models.sla_info(d, agora, cfg)
        sla_prio[d["prioridade"]][1] += 1
        if info["estado"] == "cumprido":
            sla_prio[d["prioridade"]][0] += 1
    tot_dentro = sum(v[0] for v in sla_prio.values())
    tot = sum(v[1] for v in sla_prio.values())

    # situação atual (independe do período): demandas em aberto
    atrasadas = vencendo = 0
    for d in todas:
        if d["status"] != "Concluído":
            est = models.sla_info(d, agora, cfg)["estado"]
            atrasadas += est == "atrasada"
            vencendo += est == "vencendo"

    todos_itens = itens_checklist(todas)
    itens_receb = [i for i in todos_itens if no_periodo(i["aberta_dt"])]
    itens_concl = [i for i in todos_itens if i["feito"] and no_periodo(i["concluida_dt"])]
    incluir = contar_checklist()
    cont_receb = recebidas + (itens_receb if incluir else [])    # volume: demandas (+ caixinhas)
    cont_concl = concluidas + (itens_concl if incluir else [])

    def ranking(itens, chave, limite=10):
        return Counter(chave(d) for d in itens).most_common(limite)

    por_solicitante = ranking(cont_receb, lambda d: d["solicitante"])
    por_categoria = ranking(cont_receb, lambda d: d["categoria"])
    cont_prio = Counter(d["prioridade"] for d in cont_receb)
    por_prioridade = [(p, cont_prio.get(p, 0)) for p in models.PRIORIDADES]

    causas, rotulos = Counter(), {}
    for d in concluidas:
        causa = (d.get("causa_raiz") or "").strip()
        if causa:
            k = normalizar(causa)
            rotulos.setdefault(k, causa)
            causas[k] += 1
    causas_rank = [(rotulos[k], n) for k, n in causas.most_common(10)]

    # série temporal
    ab, co = Counter(), Counter()
    for d in cont_receb:
        ab[_bucket(d["aberta_dt"], gran)] += 1
    for d in cont_concl:
        co[_bucket(d["concluida_dt"], gran)] += 1
    datas = list(ab) + list(co)
    ini = _bucket(de, gran) if de else (min(datas) if datas else _bucket(agora, gran))
    fim = _bucket(ate if ate and ate < agora else agora, gran)
    if datas and not ate:
        fim = max(fim, max(datas))
    serie_dias = []
    cur = ini
    while cur <= fim:
        serie_dias.append(cur)
        cur = _proximo(cur, gran)
    serie_dias = serie_dias[-MAX_BUCKETS:]

    # tempo do analista em cada status dentro do período (apenas dias trabalhados)
    estados = {e: [0.0, 0] for e in models.ESTADOS_ANALISTA if e != models.ATIVO}  # [segundos, vezes]
    for estado, ini_e, fim_e in models.intervalos_presenca():
        a, b = max(ini_e, de) if de else ini_e, min(fim_e, ate) if ate else fim_e
        if a < b and estado in estados:
            estados[estado][0] += calendario.segundos_dias_uteis(a, b, cal)
            estados[estado][1] += 1

    return {
        "tempo_estados": estados,
        "de": de, "ate": ate, "gran": gran,
        "recebidas": len(cont_receb),
        "abertas": sum(d["status"] == "Aberto" for d in cont_receb),
        "em_analise": sum(d["status"] == "Em análise" for d in cont_receb),
        "concluidas": len(cont_concl),
        "checklist_incluido": incluir,
        "itens_recebidos": len(itens_receb),
        "itens_feitos": sum(i["feito"] for i in itens_receb),
        "itens_concluidos": len(itens_concl),
        "atrasadas": atrasadas, "vencendo": vencendo,
        "tempo_analise": _media(t_analise), "tempo_resolucao": _media(t_resolucao),
        "pct_prazo": (tot_dentro / tot * 100) if tot else None,
        "sla_dentro": tot_dentro, "sla_total": tot,
        "sla_por_prioridade": sla_prio,
        "por_solicitante": por_solicitante, "por_categoria": por_categoria,
        "por_prioridade": por_prioridade, "causas": causas_rank,
        "serie": {
            "rotulos": [_rotulo(d, gran) for d in serie_dias],
            "abertas": [ab.get(d, 0) for d in serie_dias],
            "concluidas": [co.get(d, 0) for d in serie_dias],
        },
        "demandas_periodo": recebidas,
    }
