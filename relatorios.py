"""Exportação para Excel (lista + métricas), PDF de uma demanda e backup."""
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import anexos
import checklist
import db
import models
from utils import fmt_dt, fmt_dur

# ------------------------------------------------------------------ Excel
_CAB = PatternFill("solid", fgColor="2C3E50")
_FONTE_CAB = Font(bold=True, color="FFFFFF")


def _cabecalho(ws, linha, titulos):
    for i, t in enumerate(titulos, 1):
        c = ws.cell(row=linha, column=i, value=t)
        c.fill, c.font = _CAB, _FONTE_CAB
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _ajustar(ws, maximo=60):
    for col in ws.columns:
        tam = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(tam + 2, 10), maximo)


def _periodo_txt(m):
    de = m["de"].strftime("%d/%m/%Y") if m["de"] else "início"
    ate = m["ate"].strftime("%d/%m/%Y") if m["ate"] else "hoje"
    return f"{de} a {ate}"


def exportar_excel(caminho, demandas: list, metricas: dict = None) -> None:
    """Gera .xlsx com a lista de demandas e (opcionalmente) o resumo das métricas."""
    cfg = models.sla_config()
    wb = Workbook()
    ws = wb.active
    ws.title = "Demandas"
    cols = ["Número", "Título", "Solicitante", "Setor/Filial", "Categoria", "Prioridade", "Status",
            "Abertura", "Início da análise", "Conclusão", "Tempo decorrido", "Prazo (SLA)",
            "Situação do prazo", "Descrição", "Solução", "Causa raiz", "Subdemanda de", "Subdemandas (concl./total)"]
    _cabecalho(ws, 1, cols)
    agora = datetime.now()
    for d in demandas:
        info = models.sla_info(d, agora, cfg)
        ws.append([d["numero"], d["titulo"], d["solicitante"], d["setor"], d["categoria"], d["prioridade"],
                   d["status"], fmt_dt(d["aberta_em"]), fmt_dt(d["analise_em"]), fmt_dt(d["concluida_em"]),
                   fmt_dur(models.tempo_decorrido(d, agora, cfg["cal"])), info["prazo"].strftime("%d/%m/%Y %H:%M"),
                   info["texto"], d["descricao"], d["solucao"] or "", d["causa_raiz"] or "", d["pai_numero"] or "",
                   f"{d['n_sub_concl']}/{d['n_sub']}" if d["n_sub"] else ""])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    _ajustar(ws, 45)
    for linha in ws.iter_rows(min_row=2):
        for c in linha:
            c.alignment = Alignment(vertical="top", wrap_text=True)

    if metricas:
        m = metricas
        r = wb.create_sheet("Resumo")
        r["A1"] = "Resumo das métricas"
        r["A1"].font = Font(bold=True, size=14)
        r["A2"] = f"Período: {_periodo_txt(m)}"
        linhas = [
            ("Demandas recebidas no período", m["recebidas"]),
            ("  ainda em Aberto", m["abertas"]),
            ("  em análise", m["em_analise"]),
            ("Concluídas no período", m["concluidas"]),
            ("Tempo médio até iniciar análise", fmt_dur(m["tempo_analise"]) if m["tempo_analise"] is not None else "—"),
            ("Tempo médio de resolução", fmt_dur(m["tempo_resolucao"]) if m["tempo_resolucao"] is not None else "—"),
            ("% resolvidas dentro do prazo (SLA)",
             f"{m['pct_prazo']:.1f}% ({m['sla_dentro']}/{m['sla_total']})" if m["pct_prazo"] is not None else "—"),
            ("Demandas atrasadas agora", m["atrasadas"]),
            ("Demandas perto de vencer agora", m["vencendo"]),
            ("Itens de checklist no período (feitos/total)", f"{m['itens_feitos']}/{m['itens_recebidos']}"),
            ("Itens de checklist somados nas contagens", "Sim" if m["checklist_incluido"] else "Não"),
        ] + [(models.ROTULO_TEMPO_ESTADO[nome], f"{fmt_dur(seg) if seg else '—'} ({vezes}x)")
             for nome, (seg, vezes) in m["tempo_estados"].items()]
        for i, (k, v) in enumerate(linhas, 4):
            r.cell(row=i, column=1, value=k).font = Font(bold=True)
            r.cell(row=i, column=2, value=v)
        lin = 4 + len(linhas) + 1
        _cabecalho(r, lin, ["Prioridade", "Prazo (h)", "Concluídas", "Dentro do prazo", "% no prazo"])
        for p in models.PRIORIDADES:
            dentro, tot = m["sla_por_prioridade"][p]
            lin += 1
            r.append([p, cfg["horas"][p], tot, dentro, f"{dentro / tot * 100:.0f}%" if tot else "—"])
        _ajustar(r, 50)

        def aba_ranking(nome, titulo, dados):
            a = wb.create_sheet(nome)
            _cabecalho(a, 1, [titulo, "Quantidade"])
            for k, v in dados:
                a.append([k, v])
            _ajustar(a)

        aba_ranking("Por solicitante", "Solicitante", m["por_solicitante"])
        aba_ranking("Por categoria", "Categoria", m["por_categoria"])
        aba_ranking("Por prioridade", "Prioridade", m["por_prioridade"])
        aba_ranking("Causas raiz", "Causa raiz", m["causas"])
        s = wb.create_sheet("Volume")
        _cabecalho(s, 1, ["Período", "Abertas", "Concluídas"])
        for rot, a, c in zip(m["serie"]["rotulos"], m["serie"]["abertas"], m["serie"]["concluidas"]):
            s.append([rot, a, c])
        _ajustar(s)
    wb.save(caminho)


# -------------------------------------------------------------------- PDF
def gerar_pdf(caminho, demanda_id: int, incluir_notas: bool = False) -> None:
    """PDF de uma demanda (dados, imagens, histórico e resolução) para enviar ao solicitante."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    d = models.obter_demanda(demanda_id)
    eventos = models.eventos_da_demanda(demanda_id)
    info = models.sla_info(d)
    est = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=est["Title"], fontSize=18, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=est["Heading2"], fontSize=12, spaceBefore=12, spaceAfter=4,
                        textColor=colors.HexColor("#2c3e50"))
    corpo = ParagraphStyle("c", parent=est["BodyText"], fontSize=10, leading=14)
    peq = ParagraphStyle("p", parent=corpo, fontSize=8.5, textColor=colors.HexColor("#555555"))

    def txt(t):
        return Paragraph(escape(str(t or "")).replace("\n", "<br/>"), corpo)

    def imagens(caminhos):
        blocos = []
        for rel in caminhos:
            p = anexos.caminho_abs(rel)
            try:
                w, h = ImageReader(str(p)).getSize()
                esc = min(16 * cm / w, 9 * cm / h, 1.0 * 1e9)
                blocos.append(Spacer(1, 4))
                blocos.append(Image(str(p), width=w * esc, height=h * esc))
            except Exception:
                blocos.append(Paragraph(f"(imagem indisponível: {escape(p.name)})", peq))
        return blocos

    cor_status = {"Aberto": "#0d6efd", "Em análise": "#d98a00", "Concluído": "#198754"}
    story = [
        Paragraph(f"Demanda {escape(d['numero'])}", h1),
        Paragraph(escape(d["titulo"]), ParagraphStyle("t", parent=corpo, fontSize=12, leading=16)),
        Spacer(1, 8),
    ]
    dados = [
        ["Status", Paragraph(f"<font color='{cor_status[d['status']]}'><b>{d['status']}</b></font>", corpo),
         "Prioridade", d["prioridade"]],
        ["Solicitante", Paragraph(escape(d["solicitante"]), corpo), "Setor/Filial", Paragraph(escape(d["setor"] or "—"), corpo)],
        ["Categoria", Paragraph(escape(d["categoria"]), corpo), "Abertura", fmt_dt(d["aberta_em"])],
        ["Início da análise", fmt_dt(d["analise_em"]), "Conclusão", fmt_dt(d["concluida_em"])],
    ]
    if d["concluida_dt"]:
        dados.append(["Tempo total", fmt_dur(models.tempo_decorrido(d)),
                      "Prazo (SLA)", info["texto"]])
    t = Table(dados, colWidths=[3.2 * cm, 5.3 * cm, 3.2 * cm, 5.3 * cm])
    t.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f4")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef1f4")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8cdd2")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [t, Paragraph("Descrição", h2), txt(checklist.para_pdf(d["descricao"]))]
    if d["pai_numero"]:
        story.append(Paragraph(f"Subdemanda de {escape(d['pai_numero'])}", peq))
    subs = models.subdemandas_da(demanda_id)
    if subs:
        story.append(Paragraph(f"Subdemandas ({sum(s['status'] == 'Concluído' for s in subs)} de {len(subs)} concluídas)", h2))
        for s in subs:
            story.append(Paragraph(f"{escape(s['numero'])} — {escape(s['titulo'])} ({s['status']})", corpo))

    ab = next((e for e in eventos if e["tipo"] == "abertura"), None)
    if ab and ab["imagens"]:
        story += [Paragraph("Imagens da abertura", h2)] + imagens(ab["imagens"])

    resolucoes = [e for e in eventos if e["tipo"] == "resolucao"]
    if d["status"] == "Concluído" and resolucoes:
        r = resolucoes[-1]
        bloco = [Paragraph("Resolução", h2), txt(r["texto"])]
        if r["extra"]:
            bloco.append(Spacer(1, 4))
            bloco.append(Paragraph(f"<b>Causa raiz:</b> {escape(r['extra'])}", corpo))
        bloco.append(Paragraph(f"Concluída em {fmt_dt(r['criado_em'])}", peq))
        story += bloco + imagens(r["imagens"])

    story.append(Paragraph("Histórico", h2))
    for e in eventos:
        if e["tipo"] == "comentario" and not incluir_notas:
            continue
        if e["tipo"] in ("edicao", "resolucao", "prazo", "sub", "check"):
            continue
        if e["tipo"] == "abertura":
            linha = "Demanda aberta"
        elif e["tipo"] == "status":
            linha = f"Status alterado: {e['status_de']} para {e['status_para']}"
        else:
            linha = "Nota"
        item = [Paragraph(f"<b>{fmt_dt(e['criado_em'])}</b> — {escape(linha)}", corpo)]
        if e["texto"]:
            item.append(txt(e["texto"]))
        if e["tipo"] == "comentario":
            item += imagens(e["imagens"])
        story.append(KeepTogether(item + [Spacer(1, 4)]))

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(2 * cm, 1.2 * cm, f"{d['numero']} — gerado em {datetime.now():%d/%m/%Y %H:%M}")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Página {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(caminho), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                      bottomMargin=2 * cm, title=f"Demanda {d['numero']}").build(
        story, onFirstPage=rodape, onLaterPages=rodape)


# ----------------------------------------------------------------- Backup
def criar_backup(destino=None):
    """Zip com demandas.db (cópia consistente) e a pasta anexos/. Retorna o caminho do .zip."""
    if destino is None:
        db.BACKUP_DIR.mkdir(exist_ok=True)
        destino = db.BACKUP_DIR / f"backup_demandas_{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        dst = sqlite3.connect(tmp)
        db.conn().backup(dst)
        dst.close()
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp, "demandas.db")
            if db.ANEXOS_DIR.exists():
                for f in db.ANEXOS_DIR.rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(db.BASE_DIR).as_posix())
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return destino
