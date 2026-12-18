"""Excel & PDF export (MEDVORA branded)."""
import io
from datetime import datetime

from flask import current_app
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

EMERALD = "087F73"
TEAL = "123C3A"
MINT = "DDF3EB"


def _hospital():
    try:
        return current_app.config.get("HOSPITAL_NAME", "Medvora General Hospital")
    except RuntimeError:
        return "Medvora General Hospital"


def export_xlsx(title, columns, rows, money_cols=(), int_cols=(), summary=None, period=None, total_cols=()):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:28]
    ws.sheet_view.showGridLines = False
    ws["A1"] = "medvora"
    ws["A1"].font = Font(name="Calibri", size=20, bold=True, color=EMERALD)
    ws["A2"] = "Better Stock, Better Care."
    ws["A2"].font = Font(italic=True, color="64748B")
    ws["A3"] = title
    ws["A3"].font = Font(size=14, bold=True, color=TEAL)
    ws["A4"] = _hospital()
    ws["A5"] = f"Periode: {period or '-'}   |   Dibuat: {datetime.now():%d/%m/%Y %H:%M}"
    ws["A5"].font = Font(color="64748B")
    r = 7
    for label, val in (summary or []):
        ws.cell(r, 1, label).font = Font(bold=True, color=TEAL)
        c = ws.cell(r, 2, val)
        c.alignment = Alignment(horizontal="left")
        r += 1
    r += 1
    header_row = r
    thin = Side(style="thin", color="E2E8F0")
    for i, col in enumerate(columns, 1):
        c = ws.cell(r, i, col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=EMERALD)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    ws.row_dimensions[r].height = 24
    first = r + 1
    for row in rows:
        r += 1
        for i, v in enumerate(row, 1):
            c = ws.cell(r, i, v)
            c.border = Border(bottom=thin)
            if (i - 1) in money_cols:
                c.number_format = '"Rp" #,##0'
            elif (i - 1) in int_cols or isinstance(v, int):
                c.number_format = "#,##0"
            if (r - first) % 2 == 1:
                c.fill = PatternFill("solid", fgColor="F4F7F8")
    if total_cols and rows:
        r += 1
        ws.cell(r, 1, "TOTAL").font = Font(bold=True)
        for i in total_cols:
            L = get_column_letter(i + 1)
            c = ws.cell(r, i + 1, f"=SUM({L}{first}:{L}{r - 1})")
            c.font = Font(bold=True)
            c.number_format = '"Rp" #,##0' if i in money_cols else "#,##0"
            c.fill = PatternFill("solid", fgColor=MINT)
    for i, col in enumerate(columns, 1):
        width = max([len(str(col))] + [len(str(rw[i - 1])) for rw in rows[:200] if i - 1 < len(rw)])
        ws.column_dimensions[get_column_letter(i)].width = min(46, max(11, width + 3))
    ws.freeze_panes = ws.cell(header_row + 1, 1)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _logo(canvas, x, y, size=9 * mm):
    """MEDVORA icon drawn with primitives: rounded emerald tile, M glyph and medical cross."""
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#" + EMERALD))
    canvas.roundRect(x, y, size, size, size * 0.26, stroke=0, fill=1)
    canvas.setStrokeColor(colors.white)
    canvas.setLineWidth(size * 0.09)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    p = canvas.beginPath()
    p.moveTo(x + size * 0.2, y + size * 0.24)
    p.lineTo(x + size * 0.2, y + size * 0.72)
    p.lineTo(x + size * 0.5, y + size * 0.44)
    p.lineTo(x + size * 0.8, y + size * 0.72)
    p.lineTo(x + size * 0.8, y + size * 0.24)
    canvas.drawPath(p, stroke=1, fill=0)
    canvas.setFillColor(colors.HexColor("#DDF3EB"))
    cx, cy, a = x + size * 0.5, y + size * 0.74, size * 0.05
    canvas.rect(cx - a, cy - a * 3, a * 2, a * 6, stroke=0, fill=1)
    canvas.rect(cx - a * 3, cy - a, a * 6, a * 2, stroke=0, fill=1)
    canvas.restoreState()


def export_pdf(title, columns, rows, summary=None, period=None, orientation="landscape", money_cols=(), col_widths=None):
    buf = io.BytesIO()
    size = landscape(A4) if orientation == "landscape" else A4
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=34 * mm, bottomMargin=16 * mm,
                            title=f"MEDVORA - {title}", author="MEDVORA")
    st = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=st["Normal"], fontSize=7.4, leading=9)
    head = ParagraphStyle("head", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    hospital = _hospital()
    generated = datetime.now().strftime("%d/%m/%Y %H:%M")

    def decorate(canvas, d):
        w, h = size
        _logo(canvas, 14 * mm, h - 22 * mm)
        canvas.setFillColor(colors.HexColor("#" + EMERALD))
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawString(26 * mm, h - 16.5 * mm, "medvora")
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.setFont("Helvetica-Oblique", 7)
        canvas.drawString(26 * mm, h - 20.5 * mm, "Better Stock, Better Care.")
        canvas.setFillColor(colors.HexColor("#" + TEAL))
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawRightString(w - 14 * mm, h - 14 * mm, title)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#334155"))
        canvas.drawRightString(w - 14 * mm, h - 19 * mm, hospital)
        canvas.drawRightString(w - 14 * mm, h - 23 * mm, f"Periode: {period or '-'}")
        canvas.setStrokeColor(colors.HexColor("#" + EMERALD))
        canvas.setLineWidth(1.2)
        canvas.line(14 * mm, h - 27 * mm, w - 14 * mm, h - 27 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(14 * mm, 9 * mm, f"Dibuat {generated} - MEDVORA Intelligent Hospital Inventory Management")
        canvas.drawRightString(w - 14 * mm, 9 * mm, f"Halaman {canvas.getPageNumber()}")

    story = []
    if summary:
        cells = [[Paragraph(f"<font color='#64748B'>{k}</font><br/><b>{v}</b>", small) for k, v in summary[i:i + 4]]
                 for i in range(0, len(summary), 4)]
        width = size[0] - 28 * mm
        for row in cells:
            while len(row) < 4:
                row.append("")
        t = Table(cells, colWidths=[width / 4] * 4)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#" + MINT)), ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
                               ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.white), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story += [t, Spacer(1, 6 * mm)]
    data = [[Paragraph(str(c), head) for c in columns]]
    for r in rows:
        data.append([Paragraph(("Rp {:,.0f}".format(v).replace(",", ".") if (i in money_cols and isinstance(v, (int, float))) else ("" if v is None else str(v))), small)
                     for i, v in enumerate(r)])
    if len(data) == 1:
        data.append([Paragraph("Tidak ada data pada periode/filter ini.", small)] + [""] * (len(columns) - 1))
    width = size[0] - 28 * mm
    tbl = Table(data, repeatRows=1, colWidths=col_widths or [width / len(columns)] * len(columns))
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + EMERALD)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7F8")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E2E8F0")), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    story.append(tbl)
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    buf.seek(0)
    return buf
