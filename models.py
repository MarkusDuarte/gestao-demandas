"""Regras de negócio e operações de dados (solicitantes, categorias, demandas, SLA)."""
import re
from datetime import datetime, timedelta

import anexos
import calendario
import checklist
import db
from utils import agora_str, fmt_dur, normalizar, parse_db

STATUS = ["Aberto", "Em análise", "Concluído"]
PRIORIDADES = ["Baixa", "Média", "Alta", "Urgente"]
SLA_PADRAO_H = {"Urgente": 4, "Alta": 24, "Média": 72, "Baixa": 120}
ALERTA_PADRAO = 75  # % do prazo consumido para marcar "vencendo"
ATIVO = "Ativo"
ESTADOS_ANALISTA = [ATIVO, "Em pausa", "Visita externa", "Offline"]
ESTADOS_RELOGIO_PARADO = ("Visita externa", "Offline")
ROTULO_TEMPO_ESTADO = {"Em pausa": "Tempo em pausa", "Visita externa": "Tempo em visita externa",
                       "Offline": "Tempo offline"}


class ErroValidacao(ValueError):
    """Erro de regra/validação com mensagem amigável para o usuário."""


# ---------------------------------------------------------------- config
def cfg_get(chave, padrao=None):
    r = db.conn().execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
    return r["valor"] if r else padrao


def cfg_set(chave, valor) -> None:
    with db.conn() as c:
        c.execute("INSERT INTO config(chave, valor) VALUES(?, ?) "
                  "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, str(valor)))


def calendario_config() -> tuple:
    """(dias da semana sem trabalho, feriados, paradas do relógio). Padrão: sábado e domingo."""
    folgas = {int(x) for x in str(cfg_get("dias_nao_trab", "5,6")).split(",") if x.strip()}
    feriados = {datetime.strptime(x.strip(), "%Y-%m-%d").date()
                for x in str(cfg_get("feriados", "")).split(",") if x.strip()}
    return folgas, feriados, paradas_relogio()


def estado_analista() -> tuple:
    """(estado atual, desde quando) — desde é None se nunca saiu de Ativo."""
    c = db.conn()
    r = c.execute("SELECT estado, inicio FROM presenca WHERE fim IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    if r:
        return r["estado"], parse_db(r["inicio"])
    return ATIVO, parse_db(c.execute("SELECT MAX(fim) FROM presenca").fetchone()[0])


def definir_estado_analista(estado: str) -> None:
    if estado not in ESTADOS_ANALISTA:
        raise ErroValidacao("Status inválido.")
    if estado == estado_analista()[0]:
        return
    agora = agora_str()
    with db.conn() as c:
        c.execute("UPDATE presenca SET fim=? WHERE fim IS NULL", (agora,))
        if estado != ATIVO:
            c.execute("INSERT INTO presenca(estado, inicio) VALUES (?, ?)", (estado, agora))


def intervalos_presenca() -> list:
    """[(estado, inicio, fim)] em ordem; o intervalo ainda aberto termina 'agora'."""
    agora = datetime.now()
    return [(r["estado"], parse_db(r["inicio"]), parse_db(r["fim"]) or agora)
            for r in db.conn().execute("SELECT * FROM presenca ORDER BY inicio, id")]


def paradas_relogio() -> list:
    return [(i, f) for estado, i, f in intervalos_presenca() if estado in ESTADOS_RELOGIO_PARADO]


def salvar_calendario(folgas, texto_feriados: str) -> None:
    """folgas: 0 (segunda) a 6 (domingo); feriados em dd/mm/aaaa separados por vírgula ou linha."""
    if len(set(folgas)) >= 7:
        raise ErroValidacao("Pelo menos um dia da semana precisa ser trabalhado.")
    datas = set()
    for x in re.split(r"[,;\s]+", texto_feriados or ""):
        if x:
            try:
                datas.add(datetime.strptime(x, "%d/%m/%Y").date())
            except ValueError:
                raise ErroValidacao(f'Feriado inválido: "{x}". Use o formato dd/mm/aaaa.')
    cfg_set("dias_nao_trab", ",".join(str(d) for d in sorted(set(folgas))))
    cfg_set("feriados", ",".join(d.isoformat() for d in sorted(datas)))


def tempo_decorrido(d: dict, agora: datetime = None, cal: tuple = None) -> float:
    """Segundos em dias trabalhados da abertura até a conclusão (ou até agora)."""
    fim = d["concluida_dt"] or agora or datetime.now()
    return calendario.segundos_uteis(d["aberta_dt"], fim, cal or calendario_config())


def sla_config() -> dict:
    """{'horas': {prioridade: horas}, 'alerta': 0.75}"""
    horas = {}
    for p, padrao in SLA_PADRAO_H.items():
        try:
            horas[p] = float(cfg_get(f"sla_{p}", padrao))
        except (TypeError, ValueError):
            horas[p] = float(padrao)
    try:
        alerta = float(cfg_get("sla_alerta", ALERTA_PADRAO)) / 100
    except (TypeError, ValueError):
        alerta = ALERTA_PADRAO / 100
    return {"horas": horas, "alerta": alerta, "cal": calendario_config()}


def salvar_sla(horas: dict, alerta_pct: float) -> None:
    for p, h in horas.items():
        if h <= 0:
            raise ErroValidacao(f"O prazo da prioridade {p} deve ser maior que zero.")
    if not 1 <= alerta_pct <= 100:
        raise ErroValidacao("O percentual de alerta deve estar entre 1 e 100.")
    for p, h in horas.items():
        cfg_set(f"sla_{p}", h)
    cfg_set("sla_alerta", alerta_pct)


def sla_info(d: dict, agora: datetime = None, cfg: dict = None) -> dict:
    """Situação do prazo de uma demanda.

    estado: ok | vencendo | atrasada (abertas) / cumprido | estourado (concluídas)
    """
    agora = agora or datetime.now()
    cfg = cfg or sla_config()
    cal = cfg["cal"]
    aberta = d["aberta_dt"]
    limite = cfg["horas"].get(d["prioridade"], 72) * 3600  # em tempo de dias trabalhados
    prazo = calendario.somar_uteis(aberta, limite, cal)
    if d.get("prazo_dt"):  # estendido por nota de progresso
        marcado = parse_db(d.get("prazo_marcado"))
        estendido = d["prazo_dt"] if not marcado else calendario.somar_uteis(
            marcado, calendario.segundos_dias_uteis(marcado, d["prazo_dt"], cal), cal)
        if estendido > prazo:
            prazo = estendido
            limite = calendario.segundos_uteis(aberta, prazo, cal)
    if d["status"] == "Concluído" and d["concluida_dt"]:
        dur = calendario.segundos_uteis(aberta, d["concluida_dt"], cal)
        if dur <= limite:
            return {"estado": "cumprido", "texto": "Cumprido", "restante": limite - dur, "prazo": prazo}
        return {"estado": "estourado", "texto": f"Estourado (+{fmt_dur(dur - limite)})",
                "restante": limite - dur, "prazo": prazo}
    dec = calendario.segundos_uteis(aberta, agora, cal)
    resta = limite - dec
    if resta < 0:
        return {"estado": "atrasada", "texto": f"Atrasada há {fmt_dur(-resta)}", "restante": resta, "prazo": prazo}
    if dec >= limite * cfg["alerta"]:
        return {"estado": "vencendo", "texto": f"Vence em {fmt_dur(resta)}", "restante": resta, "prazo": prazo}
    return {"estado": "ok", "texto": f"No prazo ({fmt_dur(resta)})", "restante": resta, "prazo": prazo}


# ---------------------------------------------------------- solicitantes
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def listar_solicitantes(apenas_ativos=False) -> list:
    sql = "SELECT * FROM solicitantes"
    if apenas_ativos:
        sql += " WHERE ativo=1"
    sql += " ORDER BY nome COLLATE NOCASE"
    return [dict(r) for r in db.conn().execute(sql)]


def obter_solicitante(sid):
    r = db.conn().execute("SELECT * FROM solicitantes WHERE id=?", (sid,)).fetchone()
    return dict(r) if r else None


def rotulo_solicitante(s: dict) -> str:
    return f"{s['nome']} — {s['setor']}" if s.get("setor") else s["nome"]


def salvar_solicitante(sid, nome, setor="", email="", telefone="", ativo=True) -> int:
    nome, setor = (nome or "").strip(), (setor or "").strip()
    email, telefone = (email or "").strip(), (telefone or "").strip()
    if not nome:
        raise ErroValidacao("Informe o nome do solicitante.")
    if email and not _EMAIL.match(email):
        raise ErroValidacao("O e-mail informado não é válido.")
    for o in listar_solicitantes():
        if o["id"] != sid and normalizar(o["nome"]) == normalizar(nome) \
                and normalizar(o["setor"]) == normalizar(setor):
            raise ErroValidacao("Já existe um solicitante com esse nome e setor.")
    with db.conn() as c:
        if sid:
            c.execute("UPDATE solicitantes SET nome=?, setor=?, email=?, telefone=?, ativo=? WHERE id=?",
                      (nome, setor, email, telefone, int(bool(ativo)), sid))
            return sid
        return c.execute("INSERT INTO solicitantes(nome, setor, email, telefone, ativo) VALUES (?,?,?,?,?)",
                         (nome, setor, email, telefone, int(bool(ativo)))).lastrowid


def alternar_solicitante(sid) -> None:
    with db.conn() as c:
        c.execute("UPDATE solicitantes SET ativo = 1 - ativo WHERE id=?", (sid,))


def excluir_solicitante(sid) -> None:
    n = db.conn().execute("SELECT COUNT(*) FROM demandas WHERE solicitante_id=?", (sid,)).fetchone()[0]
    if n:
        raise ErroValidacao(f"Este solicitante possui {n} demanda(s) e não pode ser excluído.\n"
                            "Desative-o para que não apareça mais na lista de abertura.")
    with db.conn() as c:
        c.execute("DELETE FROM solicitantes WHERE id=?", (sid,))


# ------------------------------------------------------------ categorias
def listar_categorias(apenas_ativas=False) -> list:
    sql = "SELECT * FROM categorias" + (" WHERE ativo=1" if apenas_ativas else "") + " ORDER BY nome COLLATE NOCASE"
    return [dict(r) for r in db.conn().execute(sql)]


def salvar_categoria(cid, nome) -> int:
    nome = (nome or "").strip()
    if not nome:
        raise ErroValidacao("Informe o nome da categoria.")
    for o in listar_categorias():
        if o["id"] != cid and normalizar(o["nome"]) == normalizar(nome):
            raise ErroValidacao("Já existe uma categoria com esse nome.")
    with db.conn() as c:
        if cid:
            c.execute("UPDATE categorias SET nome=? WHERE id=?", (nome, cid))
            return cid
        return c.execute("INSERT INTO categorias(nome) VALUES (?)", (nome,)).lastrowid


def alternar_categoria(cid) -> None:
    with db.conn() as c:
        c.execute("UPDATE categorias SET ativo = 1 - ativo WHERE id=?", (cid,))


def excluir_categoria(cid) -> None:
    n = db.conn().execute("SELECT COUNT(*) FROM demandas WHERE categoria_id=?", (cid,)).fetchone()[0]
    if n:
        raise ErroValidacao(f"Esta categoria é usada em {n} demanda(s) e não pode ser excluída.\n"
                            "Desative-a para que não apareça mais na abertura.")
    with db.conn() as c:
        c.execute("DELETE FROM categorias WHERE id=?", (cid,))


# --------------------------------------------------------------- demandas
_BASE_SQL = """
SELECT d.*, s.nome AS solicitante, s.setor AS setor, s.email AS email, s.telefone AS telefone,
       c.nome AS categoria, pai.numero AS pai_numero,
       (SELECT COUNT(*) FROM demandas x WHERE x.pai_id = d.id) AS n_sub,
       (SELECT COUNT(*) FROM demandas x WHERE x.pai_id = d.id AND x.status = 'Concluído') AS n_sub_concl
FROM demandas d
LEFT JOIN demandas pai ON pai.id = d.pai_id
JOIN solicitantes s ON s.id = d.solicitante_id
LEFT JOIN categorias c ON c.id = d.categoria_id
"""


def _completar(r) -> dict:
    d = dict(r)
    d["aberta_dt"] = parse_db(d["aberta_em"])
    d["analise_dt"] = parse_db(d["analise_em"])
    d["concluida_dt"] = parse_db(d["concluida_em"])
    d["prazo_dt"] = parse_db(d.get("prazo_ate"))
    d["categoria"] = d["categoria"] or "Sem categoria"
    return d


def obter_demanda(did) -> dict:
    r = db.conn().execute(_BASE_SQL + " WHERE d.id=?", (did,)).fetchone()
    if not r:
        raise ErroValidacao("Demanda não encontrada (pode ter sido excluída).")
    return _completar(r)


def listar_demandas(status=None, solicitante_id=None, categoria_id=None, prioridade=None,
                    de=None, ate=None, texto="", somente_principais=False) -> list:
    sql, params, where = _BASE_SQL, [], []
    if somente_principais:
        where.append("d.pai_id IS NULL")
    if status:
        where.append("d.status = ?"); params.append(status)
    if solicitante_id:
        where.append("d.solicitante_id = ?"); params.append(solicitante_id)
    if categoria_id == -1:
        where.append("d.categoria_id IS NULL")
    elif categoria_id:
        where.append("d.categoria_id = ?"); params.append(categoria_id)
    if prioridade:
        where.append("d.prioridade = ?"); params.append(prioridade)
    if de:
        where.append("d.aberta_em >= ?"); params.append(de.strftime("%Y-%m-%d %H:%M:%S"))
    if ate:
        where.append("d.aberta_em <= ?"); params.append(ate.strftime("%Y-%m-%d %H:%M:%S"))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY d.aberta_em DESC, d.id DESC"
    res = [_completar(r) for r in db.conn().execute(sql, params)]
    termo = normalizar(texto)
    if termo:
        def casa(d):
            alvo = " ".join(str(d.get(k) or "") for k in
                            ("numero", "titulo", "descricao", "solicitante", "categoria", "solucao", "causa_raiz"))
            return termo in normalizar(alvo)
        res = [d for d in res if casa(d)]
    return res


def _validar_dados(titulo, solicitante_id, prioridade, descricao):
    erros = []
    if not (titulo or "").strip():
        erros.append("Informe o título da demanda.")
    if not solicitante_id:
        erros.append("Selecione um solicitante da lista.")
    if prioridade not in PRIORIDADES:
        erros.append("Selecione a prioridade.")
    if not (descricao or "").strip():
        erros.append("Informe o motivo/descrição detalhada.")
    if erros:
        raise ErroValidacao("\n".join("• " + e for e in erros))


def _anexar(c, demanda_id, evento_id, imagens, salvos: list) -> None:
    for i, item in enumerate(imagens or []):
        rel = anexos.salvar_item(item, demanda_id, i)
        salvos.append(rel)
        c.execute("INSERT INTO anexos(demanda_id, evento_id, caminho, criado_em) VALUES (?,?,?,?)",
                  (demanda_id, evento_id, rel, agora_str()))


def _evento(c, did, tipo, texto="", extra="", de=None, para=None, quando=None) -> int:
    return c.execute(
        "INSERT INTO eventos(demanda_id, tipo, texto, extra, status_de, status_para, criado_em) "
        "VALUES (?,?,?,?,?,?,?)", (did, tipo, texto, extra, de, para, quando or agora_str())).lastrowid


def _validar_abertura(dt, d=None):
    """Abertura não pode estar no futuro nem depois do início da análise/conclusão."""
    if dt > datetime.now():
        raise ErroValidacao("• A data/hora de abertura não pode estar no futuro.")
    if d:
        for dt2, nome in ((d["analise_dt"], "início da análise"), (d["concluida_dt"], "conclusão")):
            if dt2 and dt > dt2:
                raise ErroValidacao(f"• A abertura não pode ser posterior ao {nome} ({dt2:%d/%m/%Y %H:%M}).")


def criar_demanda(titulo, solicitante_id, categoria_id, prioridade, descricao, imagens=None,
                  aberta_em=None, pai_id=None) -> int:
    descricao = checklist.padronizar(descricao)
    _validar_dados(titulo, solicitante_id, prioridade, descricao)
    if pai_id:
        pai = obter_demanda(pai_id)
        if pai["status"] == "Concluído":
            raise ErroValidacao(f"• A demanda {pai['numero']} já está concluída. Reabra-a para criar subdemandas.")
    if aberta_em:
        _validar_abertura(aberta_em)
    salvos, agora, c = [], (aberta_em.strftime("%Y-%m-%d %H:%M:%S") if aberta_em else agora_str()), db.conn()
    try:
        with c:
            numero = db.proximo_numero(c)
            did = c.execute(
                "INSERT INTO demandas(numero, titulo, solicitante_id, categoria_id, prioridade, descricao, "
                "status, aberta_em, pai_id) VALUES (?,?,?,?,?,?, 'Aberto', ?, ?)",
                (numero, titulo.strip(), solicitante_id, categoria_id or None, prioridade,
                 descricao.strip(), agora, pai_id or None)).lastrowid
            ev = _evento(c, did, "abertura", quando=agora)
            if pai_id:
                _evento(c, pai_id, "sub", f"Subdemanda {numero} criada: {titulo.strip()}", quando=agora)
            _anexar(c, did, ev, imagens, salvos)
    except Exception:
        anexos.remover_arquivos(salvos)
        raise
    return did


def atualizar_demanda(did, titulo, solicitante_id, categoria_id, prioridade, descricao,
                      aberta_em=None) -> None:
    descricao = checklist.padronizar(descricao)
    _validar_dados(titulo, solicitante_id, prioridade, descricao)
    atual = obter_demanda(did)
    nova = aberta_em or atual["aberta_dt"]
    _validar_abertura(nova, atual)
    texto = "Dados da demanda foram editados."
    if nova != atual["aberta_dt"]:
        texto += f" Abertura alterada de {atual['aberta_dt']:%d/%m/%Y %H:%M} para {nova:%d/%m/%Y %H:%M}."
    with db.conn() as c:
        c.execute("UPDATE demandas SET titulo=?, solicitante_id=?, categoria_id=?, prioridade=?, descricao=?, "
                  "aberta_em=? WHERE id=?", (titulo.strip(), solicitante_id, categoria_id or None, prioridade,
                                             descricao.strip(), nova.strftime("%Y-%m-%d %H:%M:%S"), did))
        _evento(c, did, "edicao", texto)


def mudar_status(did, novo, motivo="") -> None:
    """Muda para Aberto/Em análise (inclusive reabrir). Concluir usa concluir()."""
    if novo not in STATUS:
        raise ErroValidacao("Status inválido.")
    if novo == "Concluído":
        raise ErroValidacao("Para concluir é obrigatório informar a resolução.")
    d = obter_demanda(did)
    if d["status"] == novo:
        return
    if d["status"] == "Concluído" and d["pai_id"] and obter_demanda(d["pai_id"])["status"] == "Concluído":
        raise ErroValidacao(f"A demanda principal {d['pai_numero']} já está concluída.\n"
                            "Reabra a principal antes de reabrir esta subdemanda.")
    agora = agora_str()
    with db.conn() as c:
        sets, params = ["status=?"], [novo]
        if novo == "Em análise" and not d["analise_em"]:
            sets.append("analise_em=?"); params.append(agora)
        if d["status"] == "Concluído":  # reabertura
            sets.append("concluida_em=NULL")
        c.execute(f"UPDATE demandas SET {', '.join(sets)} WHERE id=?", params + [did])
        _evento(c, did, "status", (motivo or "").strip(), de=d["status"], para=novo, quando=agora)
        if d["pai_id"] and d["status"] == "Concluído":
            _evento(c, d["pai_id"], "sub", f"Subdemanda {d['numero']} foi reaberta.", quando=agora)


def auto_analise_config() -> tuple:
    """(ativo, segundos) da regra 'passar para análise automaticamente'."""
    try:
        seg = max(1, int(float(cfg_get("auto_analise_seg", 30))))
    except (TypeError, ValueError):
        seg = 30
    return cfg_get("auto_analise", "1") == "1", seg


def salvar_extensao_nota(horas) -> None:
    try:
        h = float(str(horas).replace(",", "."))
    except ValueError:
        raise ErroValidacao("Informe as horas de extensão como número.")
    if h < 0:
        raise ErroValidacao("A extensão não pode ser negativa (use 0 para desligar).")
    cfg_set("extensao_nota_h", h)


def salvar_auto_analise(ativo: bool, segundos) -> None:
    try:
        seg = int(float(str(segundos).replace(",", ".")))
    except ValueError:
        raise ErroValidacao("Informe o tempo em segundos (número inteiro).")
    if seg < 1:
        raise ErroValidacao("O tempo deve ser de pelo menos 1 segundo.")
    cfg_set("auto_analise", "1" if ativo else "0")
    cfg_set("auto_analise_seg", seg)


def processar_auto_analise() -> int:
    """Move para 'Em análise' as demandas abertas há mais que o tempo configurado.

    O tempo conta desde a abertura ou, se a demanda foi reaberta/devolvida a 'Aberto',
    desde essa última mudança. Retorna quantas foram movidas.
    """
    ativo, seg = auto_analise_config()
    if not ativo or estado_analista()[0] in ESTADOS_RELOGIO_PARADO:
        return 0
    paradas = paradas_relogio()
    c, agora, movidas = db.conn(), datetime.now(), 0
    for r in c.execute("SELECT id, aberta_em, analise_em FROM demandas WHERE status='Aberto'").fetchall():
        ult = c.execute("SELECT MAX(criado_em) FROM eventos WHERE demanda_id=? AND tipo='status' "
                        "AND status_para='Aberto'", (r["id"],)).fetchone()[0]
        ref = max(parse_db(r["aberta_em"]), parse_db(ult)) if ult else parse_db(r["aberta_em"])
        if calendario.segundos_uteis(ref, agora, (set(), set(), paradas)) <= seg:
            continue
        quando = agora_str()
        with c:
            c.execute("UPDATE demandas SET status='Em análise', analise_em=COALESCE(analise_em, ?) WHERE id=?",
                      (quando, r["id"]))
            _evento(c, r["id"], "status", f"Passou automaticamente para análise (mais de {seg} s em aberto).",
                    de="Aberto", para="Em análise", quando=quando)
        movidas += 1
    return movidas


def _estender_prazo(c, did) -> None:
    """Nota em demanda atrasada = sinal de progresso: prazo passa a ser pelo menos agora + N horas."""
    horas = extensao_nota_horas()
    if horas <= 0:
        return
    d = obter_demanda(did)
    if d["status"] == "Concluído" or sla_info(d)["estado"] != "atrasada":
        return
    agora = datetime.now()
    cal = calendario_config()
    # sem paradas aqui: o prazo gravado vale "horas" a partir de agora; paradas futuras o empurram depois
    novo = calendario.somar_uteis(agora, horas * 3600, cal[:2])
    c.execute("UPDATE demandas SET prazo_ate=?, prazo_marcado=? WHERE id=?",
              (novo.strftime("%Y-%m-%d %H:%M:%S"), agora.strftime("%Y-%m-%d %H:%M:%S"), did))
    _evento(c, did, "prazo", f"Prazo estendido para {novo:%d/%m/%Y %H:%M} (nota de progresso em demanda atrasada).")


def hashes_importados() -> set:
    return {r[0] for r in db.conn().execute("SELECT hash FROM importados")}


def ultima_importada():
    """Data/hora da mensagem mais recente já tratada (ou None)."""
    r = db.conn().execute("SELECT MAX(quando) FROM importados").fetchone()[0]
    return parse_db(r)


def marcar_importadas(mensagens: list, demanda_id=None) -> None:
    """Registra mensagens como tratadas, para não reaparecerem nas próximas importações."""
    import whatsapp
    with db.conn() as c:
        for m in mensagens:
            c.execute("INSERT OR REPLACE INTO importados(hash, quando, demanda_id, criado_em) VALUES (?,?,?,?)",
                      (whatsapp.hash_msg(m), m["quando"].strftime("%Y-%m-%d %H:%M:%S") if m["quando"] else None,
                       demanda_id, agora_str()))


def concluir(did, solucao, causa_raiz="", imagens=None) -> None:
    if not (solucao or "").strip():
        raise ErroValidacao("• Informe a descrição da solução.")
    d = obter_demanda(did)
    if d["status"] == "Concluído":
        raise ErroValidacao("Esta demanda já está concluída.")
    pend = subdemandas_pendentes(did)
    if pend:
        raise ErroValidacao(_msg_pendentes(pend))
    agora, salvos, c = agora_str(), [], db.conn()
    try:
        with c:
            c.execute("UPDATE demandas SET status='Concluído', concluida_em=?, solucao=?, causa_raiz=? "
                      "WHERE id=?", (agora, solucao.strip(), (causa_raiz or "").strip(), did))
            _evento(c, did, "status", de=d["status"], para="Concluído", quando=agora)
            ev = _evento(c, did, "resolucao", solucao.strip(), (causa_raiz or "").strip(), quando=agora)
            _anexar(c, did, ev, imagens, salvos)
            if d["pai_id"]:
                x = c.execute("SELECT COUNT(*) t, SUM(status='Concluído') c FROM demandas WHERE pai_id=?",
                              (d["pai_id"],)).fetchone()
                _evento(c, d["pai_id"], "sub",
                        f"Subdemanda {d['numero']} concluída ({x['c']} de {x['t']} concluídas).", quando=agora)
    except Exception:
        anexos.remover_arquivos(salvos)
        raise


def extensao_nota_horas() -> float:
    try:
        return max(0.0, float(cfg_get("extensao_nota_h", 2)))
    except (TypeError, ValueError):
        return 2.0


def comentar(did, texto, imagens=None) -> None:
    if not (texto or "").strip():
        raise ErroValidacao("• Escreva o texto da nota.")
    salvos, c = [], db.conn()
    try:
        with c:
            ev = _evento(c, did, "comentario", texto.strip())
            _anexar(c, did, ev, imagens, salvos)
            _estender_prazo(c, did)
    except Exception:
        anexos.remover_arquivos(salvos)
        raise


def marcar_item(did, linha: int, feito: bool, texto: str) -> None:
    """Marca/desmarca um item do checklist (linha da descrição) e registra na linha do tempo."""
    d = obter_demanda(did)
    if d["status"] == "Concluído":
        raise ErroValidacao("A demanda está concluída. Reabra-a para alterar o checklist.")
    linhas = d["descricao"].split("\n")
    item = checklist.ler_linha(linhas[linha]) if 0 <= linha < len(linhas) else None
    if not item or item[1] != texto:
        raise ErroValidacao("O checklist mudou. Atualize a tela (F5) e tente novamente.")
    if item[0] == feito:
        return
    linhas[linha] = checklist.montar_linha(feito, texto)
    nova = "\n".join(linhas)
    feitos, total = checklist.progresso(nova)
    with db.conn() as c:
        c.execute("UPDATE demandas SET descricao=? WHERE id=?", (nova, did))
        _evento(c, did, "check", f"{'Concluído' if feito else 'Desmarcado'}: {texto}  ({feitos}/{total})")


def subdemandas_da(did) -> list:
    """Subdemandas diretas, em ordem de criação."""
    return [_completar(r) for r in db.conn().execute(_BASE_SQL + " WHERE d.pai_id=? ORDER BY d.id", (did,))]


def subdemandas_pendentes(did) -> list:
    return [s for s in subdemandas_da(did) if s["status"] != "Concluído"]


def _msg_pendentes(pend: list) -> str:
    linhas = "\n".join(f"• {s['numero']} — {s['titulo']} ({s['status']})" for s in pend)
    return (f"Não é possível concluir: há {len(pend)} subdemanda(s) pendente(s).\n\n{linhas}\n\n"
            "Conclua as subdemandas primeiro.")


def _descendentes(did) -> list:
    """Ids de todas as subdemandas (qualquer nível) abaixo de did."""
    achados, fila = [], [did]
    while fila:
        filhos = [r[0] for r in db.conn().execute("SELECT id FROM demandas WHERE pai_id=?", (fila.pop(),))]
        achados += filhos
        fila += filhos
    return achados


def contar_descendentes(did) -> int:
    return len(_descendentes(did))


def excluir_demanda(did) -> None:
    """Exclui a demanda e todas as suas subdemandas (com histórico e imagens)."""
    d = obter_demanda(did)
    ids = _descendentes(did) + [did]
    with db.conn() as c:
        for i in ids:
            c.execute("DELETE FROM demandas WHERE id=?", (i,))
        if d["pai_id"]:
            _evento(c, d["pai_id"], "sub", f"Subdemanda {d['numero']} foi excluída.")
    for i in ids:
        anexos.remover_pasta_demanda(i)


def resumo_eventos(did) -> tuple:
    """(quantidade, último id) — para saber se a linha do tempo mudou."""
    return tuple(db.conn().execute("SELECT COUNT(*), MAX(id) FROM eventos WHERE demanda_id=?", (did,)).fetchone())


def eventos_da_demanda(did) -> list:
    """Linha do tempo: eventos em ordem cronológica, cada um com suas imagens."""
    c = db.conn()
    res = []
    for e in c.execute("SELECT * FROM eventos WHERE demanda_id=? ORDER BY criado_em, id", (did,)):
        e = dict(e)
        e["imagens"] = [r["caminho"] for r in
                        c.execute("SELECT caminho FROM anexos WHERE evento_id=? ORDER BY id", (e["id"],))]
        res.append(e)
    return res


def causas_existentes() -> list:
    rows = db.conn().execute(
        "SELECT causa_raiz, COUNT(*) n FROM demandas WHERE causa_raiz IS NOT NULL AND causa_raiz <> '' "
        "GROUP BY causa_raiz ORDER BY n DESC, causa_raiz")
    return [r["causa_raiz"] for r in rows]
