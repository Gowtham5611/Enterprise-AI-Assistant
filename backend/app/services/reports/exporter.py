"""Export structured research reports to DOCX and PDF without raw Markdown artifacts."""

from __future__ import annotations

import io
import re
from typing import Any

from docx import Document as DocxDocument
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_TABLE_SEP_RE = re.compile(r"^\|?[\s:\-|]+\|?$")


def _strip_markdown(text: str) -> str:
    """Remove raw markdown syntax (*, **, `, #) while keeping readable text."""
    s = _LINK_RE.sub(r"\1", text)
    s = _BOLD_RE.sub(r"\1", s)
    s = _ITALIC_RE.sub(r"\1", s)
    s = _CODE_RE.sub(r"\1", s)
    s = re.sub(r"^\s{0,3}#{1,6}\s+", "", s)
    return s.replace("**", "").strip()


def _md_to_rl_html(text: str) -> str:
    """Convert inline markdown bold/italic to clean ReportLab XML after escaping."""
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    escaped = _LINK_RE.sub(r"\1", escaped)
    escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
    escaped = _ITALIC_RE.sub(r"<i>\1</i>", escaped)
    escaped = _CODE_RE.sub(r"\1", escaped)
    return escaped.replace("**", "").strip()


def _parse_blocks(markdown_body: str) -> list[dict[str, Any]]:
    """Parse markdown text into headings, bullets, paragraphs, and tables."""
    blocks: list[dict[str, Any]] = []
    lines = markdown_body.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            table_rows: list[list[str]] = []
            while i < len(lines) and "|" in lines[i]:
                raw_row = lines[i].strip()
                if not _TABLE_SEP_RE.match(raw_row):
                    cells = [_strip_markdown(c.strip()) for c in raw_row.strip("|").split("|")]
                    table_rows.append(cells)
                i += 1
            if table_rows:
                blocks.append({"type": "table", "rows": table_rows})
            continue
        if line.startswith("### "):
            blocks.append({"type": "h3", "text": _strip_markdown(line[4:])})
        elif line.startswith("## "):
            blocks.append({"type": "h2", "text": _strip_markdown(line[3:])})
        elif line.startswith("# "):
            blocks.append({"type": "h1", "text": _strip_markdown(line[2:])})
        elif line.startswith("- ") or line.startswith("* "):
            blocks.append({"type": "bullet", "raw": line[2:], "text": _strip_markdown(line[2:])})
        else:
            blocks.append({"type": "para", "raw": line, "text": _strip_markdown(line)})
        i += 1
    return blocks


def export_report_docx(title: str, markdown_body: str) -> bytes:
    """Render a structured report into a clean DOCX with real headings, bullets, and tables."""
    doc = DocxDocument()
    doc.add_heading(_strip_markdown(title), level=0)

    for blk in _parse_blocks(markdown_body):
        btype = blk["type"]
        if btype == "h1":
            doc.add_heading(blk["text"], level=1)
        elif btype == "h2":
            doc.add_heading(blk["text"], level=2)
        elif btype == "h3":
            doc.add_heading(blk["text"], level=3)
        elif btype == "bullet":
            doc.add_paragraph(blk["text"], style="List Bullet")
        elif btype == "table":
            rows = blk["rows"]
            ncols = max(len(r) for r in rows)
            tbl = doc.add_table(rows=len(rows), cols=ncols)
            tbl.style = "Table Grid"
            for r_idx, row_vals in enumerate(rows):
                for c_idx in range(ncols):
                    cell = tbl.cell(r_idx, c_idx)
                    val = row_vals[c_idx] if c_idx < len(row_vals) else ""
                    cell.text = val
                    if r_idx == 0:
                        shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="E2E8F0"/>')
                        cell._tc.get_or_add_tcPr().append(shading)
                        for p in cell.paragraphs:
                            for run in p.runs:
                                run.bold = True
        else:
            doc.add_paragraph(blk["text"])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _draw_page_number(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawRightString(LETTER[0] - 40, 24, f"Page {doc.page}")
    canvas.restoreState()


def export_report_pdf(title: str, markdown_body: str) -> bytes:
    """Render a structured report into a clean PDF with tables, bullets, and page numbers."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=LETTER, leftMargin=48, rightMargin=48, topMargin=48, bottomMargin=42
    )
    styles = getSampleStyleSheet()
    story: list[Any] = [Paragraph(_md_to_rl_html(title), styles["Title"]), Spacer(1, 12)]

    for blk in _parse_blocks(markdown_body):
        btype = blk["type"]
        if btype == "h1":
            story.append(Paragraph(_md_to_rl_html(blk["text"]), styles["Heading1"]))
        elif btype == "h2":
            story.append(Paragraph(_md_to_rl_html(blk["text"]), styles["Heading2"]))
        elif btype == "h3":
            story.append(Paragraph(_md_to_rl_html(blk["text"]), styles["Heading3"]))
        elif btype == "bullet":
            story.append(Paragraph(f"• {_md_to_rl_html(blk['raw'])}", styles["BodyText"]))
        elif btype == "table":
            rows = blk["rows"]
            ncols = max(len(r) for r in rows)
            table_data = []
            for row_vals in rows:
                padded = [
                    Paragraph(
                        _md_to_rl_html(row_vals[c] if c < len(row_vals) else ""),
                        styles["BodyText"],
                    )
                    for c in range(ncols)
                ]
                table_data.append(padded)
            tbl = Table(table_data, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(tbl)
            story.append(Spacer(1, 6))
        else:
            story.append(Paragraph(_md_to_rl_html(blk["raw"]), styles["BodyText"]))
        story.append(Spacer(1, 4))

    doc.build(story, onFirstPage=_draw_page_number, onLaterPages=_draw_page_number)
    return buf.getvalue()
