"""Document parsers for PDF (two-column + table aware, OCR), DOCX, XLSX, CSV, TXT, MD."""

from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)

_PAGE_NUM_RE = re.compile(r"^\s*(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?\s*$", re.IGNORECASE)
_SEPARATOR_RE = re.compile(r"^[\s_\-=*·•.]{3,}$")
_BOILERPLATE_RE = re.compile(
    r"^\s*(?:confidential|draft|all rights reserved|authorized licensed use limited to.*|"
    r"downloaded on .* from ieee xplore.*|978-1-.*|979-8-.*)\s*$",
    re.IGNORECASE,
)


def _is_noise_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    return bool(_PAGE_NUM_RE.match(s) or _SEPARATOR_RE.match(s) or _BOILERPLATE_RE.match(s))


def _sort_blocks_reading_order(blocks: list[tuple[Any, ...]], page_width: float) -> list[str]:
    """Sort PyMuPDF text blocks in reading order, handling two-column layouts."""
    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]
    if not text_blocks:
        return []

    mid_x = page_width * 0.5
    left_col: list[tuple[Any, ...]] = []
    right_col: list[tuple[Any, ...]] = []
    full_width: list[tuple[Any, ...]] = []

    for b in text_blocks:
        x0, _y0, x1, _y1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
        width = x1 - x0
        if width > page_width * 0.62 or (x0 < mid_x * 0.85 and x1 > mid_x * 1.15):
            full_width.append(b)
        elif x1 <= page_width * 0.55:
            left_col.append(b)
        elif x0 >= page_width * 0.45:
            right_col.append(b)
        else:
            full_width.append(b)

    is_two_column = len(left_col) >= 2 and len(right_col) >= 2
    if not is_two_column:
        ordered = sorted(text_blocks, key=lambda b: (round(float(b[1]), 1), float(b[0])))
        return [str(b[4]).strip() for b in ordered]

    # Separate top full-width (title/abstract) and bottom full-width from column body
    col_min_y = min(float(b[1]) for b in left_col + right_col)
    col_max_y = max(float(b[3]) for b in left_col + right_col)
    top_full = sorted(
        [b for b in full_width if float(b[1]) <= col_min_y],
        key=lambda b: (float(b[1]), float(b[0])),
    )
    mid_full = sorted(
        [b for b in full_width if col_min_y < float(b[1]) < col_max_y],
        key=lambda b: (float(b[1]), float(b[0])),
    )
    bot_full = sorted(
        [b for b in full_width if float(b[1]) >= col_max_y],
        key=lambda b: (float(b[1]), float(b[0])),
    )
    left_sorted = sorted(left_col, key=lambda b: (float(b[1]), float(b[0])))
    right_sorted = sorted(right_col, key=lambda b: (float(b[1]), float(b[0])))

    ordered = top_full + left_sorted + right_sorted + mid_full + bot_full
    return [str(b[4]).strip() for b in ordered]


_FIND_TABLES_SUPPORTED: bool | None = None


def _extract_tables_from_words(page: Any) -> list[str]:
    """Pure-Python table detector using PyMuPDF word coordinates when _features is unavailable."""
    try:
        words = page.get_text("words") or []
    except Exception:
        return []
    if len(words) < 6:
        return []

    # Group words into visual lines by y-coordinate
    lines_map: dict[int, list[tuple[float, float, str]]] = {}
    for w in words:
        y_bin = round(float(w[1]) / 4.0) * 4
        lines_map.setdefault(y_bin, []).append((float(w[0]), float(w[2]), str(w[4])))

    sorted_ys = sorted(lines_map.keys())
    parsed_rows: list[tuple[int, list[str]]] = []
    for y in sorted_ys:
        row_words = sorted(lines_map[y], key=lambda item: item[0])
        cells: list[str] = []
        cur: list[str] = [row_words[0][2]]
        prev_x1 = row_words[0][1]
        for x0, x1, txt in row_words[1:]:
            if x0 - prev_x1 > 14.0:
                cells.append(" ".join(cur))
                cur = [txt]
            else:
                cur.append(txt)
            prev_x1 = max(prev_x1, x1)
        cells.append(" ".join(cur))
        parsed_rows.append((y, cells))

    # Find contiguous blocks of >= 3 lines that each have >= 2 columns
    tables_md: list[str] = []
    run: list[list[str]] = []
    prev_y: int | None = None
    for y, cells in parsed_rows:
        if len(cells) >= 2 and (prev_y is None or y - prev_y <= 28):
            run.append(cells)
        else:
            if len(run) >= 3:
                header = run[0]
                lines = [" | ".join(header)]
                for r in run[1:]:
                    lines.append(" | ".join(r))
                tables_md.append("\n".join(lines))
            run = [cells] if len(cells) >= 2 else []
        prev_y = y
    if len(run) >= 3:
        header = run[0]
        lines = [" | ".join(header)]
        for r in run[1:]:
            lines.append(" | ".join(r))
        tables_md.append("\n".join(lines))
    return tables_md


def _extract_tables_markdown(page: Any) -> list[str]:
    """Extract tables from a PyMuPDF page as intact markdown tables."""
    global _FIND_TABLES_SUPPORTED
    if _FIND_TABLES_SUPPORTED is None:
        try:
            import pymupdf._features  # noqa: F401

            _FIND_TABLES_SUPPORTED = True
        except Exception:
            _FIND_TABLES_SUPPORTED = False
    if _FIND_TABLES_SUPPORTED is False:
        return _extract_tables_from_words(page)
    tables_md: list[str] = []
    try:
        try:
            finder = page.find_tables(use_layout=False)
        except TypeError:
            finder = page.find_tables()
        for tbl in getattr(finder, "tables", []) or []:
            rows = tbl.extract() or []
            cleaned_rows: list[list[str]] = []
            for r in rows:
                vals = [str(c or "").replace("\n", " ").strip() for c in r]
                if any(vals):
                    cleaned_rows.append(vals)
            if len(cleaned_rows) < 2:
                continue
            header = cleaned_rows[0]
            lines = [
                " | ".join(header),
                " | ".join(["---"] * len(header)),
            ]
            for row in cleaned_rows[1:]:
                if len(row) == len(header):
                    pairs = [f"{h}: {v}" if h else v for h, v in zip(header, row, strict=False)]
                    lines.append(" | ".join(pairs))
                else:
                    lines.append(" | ".join(row))
            tables_md.append("\n".join(lines))
    except Exception:
        pass
    return tables_md


@dataclass
class ParsedPage:
    """Extracted text and metadata for a single logical page or sheet."""

    page_number: int
    text: str
    section_title: str | None = None
    tables: list[str] = field(default_factory=list)
    used_ocr: bool = False


def _ocr_pixmap(pix_bytes: bytes) -> str:
    """Run pytesseract OCR on a rendered page image, returning empty string if unavailable."""
    try:
        import pytesseract
        from PIL import Image

        img = Image.open(io.BytesIO(pix_bytes))
        return pytesseract.image_to_string(img).strip()
    except Exception as exc:
        logger.warning("ocr_fallback_unavailable", error=str(exc))
        return ""


def _parse_pdf_pypdf(data: bytes, on_page: Any | None = None) -> list[tuple[int, str, list[str]]]:
    """Lean PDF fallback using pure-Python `pypdf` (used inside slim AWS Lambda zip)."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    total = len(reader.pages)
    out: list[tuple[int, str, list[str]]] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        out.append((idx, txt, []))
        if on_page is not None and (idx == 1 or idx % 10 == 0 or idx == total):
            on_page(idx, total)
    return out


def parse_pdf(
    data: bytes,
    on_page: Any | None = None,
) -> list[ParsedPage]:
    """Extract block-sorted text, tables, and OCR locally; falls back to pypdf if fitz absent."""
    from concurrent.futures import ThreadPoolExecutor

    raw_pages: list[tuple[int, str, list[str]]] = []
    ocr_targets: list[tuple[int, bytes]] = []
    try:
        import fitz
    except ImportError:
        fitz = None  # type: ignore[assignment]

    if fitz is None:
        raw_pages = _parse_pdf_pypdf(data, on_page=on_page)
    else:
        with fitz.open(stream=data, filetype="pdf") as doc:
            total_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                blocks = page.get_text("blocks") or []
                block_texts = _sort_blocks_reading_order(blocks, float(page.rect.width or 612.0))
                text = "\n\n".join(block_texts).strip()
                if len(text) < 15:
                    pix = page.get_pixmap(dpi=200)
                    ocr_targets.append((idx - 1, pix.tobytes("png")))
                tables_md = _extract_tables_markdown(page)
                raw_pages.append((idx, text, tables_md))
                if on_page is not None and (idx == 1 or idx % 10 == 0 or idx == total_pages):
                    on_page(idx, total_pages)

    ocr_used_pages: set[int] = set()
    if ocr_targets:
        with ThreadPoolExecutor(max_workers=min(4, len(ocr_targets))) as pool:
            ocr_results = list(pool.map(lambda item: (item[0], _ocr_pixmap(item[1])), ocr_targets))
        for page_pos, ocr_text in ocr_results:
            if ocr_text:
                idx, _old_text, tables_md = raw_pages[page_pos]
                raw_pages[page_pos] = (idx, ocr_text, tables_md)
                ocr_used_pages.add(idx)

    # Strip repeated headers and footers across multi-page PDFs (>30% of pages)
    top_lines: Counter[str] = Counter()
    bottom_lines: Counter[str] = Counter()
    for _, text, _ in raw_pages:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        for candidate in lines[:2]:
            if len(candidate) <= 120:
                top_lines[candidate] += 1
        for candidate in lines[-2:]:
            if len(candidate) <= 120:
                bottom_lines[candidate] += 1

    min_repeat = max(2, int(len(raw_pages) * 0.3) + 1) if len(raw_pages) > 3 else 2
    repeated_headers = {k for k, v in top_lines.items() if len(raw_pages) > 2 and v >= min_repeat}
    repeated_footers = {
        k for k, v in bottom_lines.items() if len(raw_pages) > 2 and v >= min_repeat
    }

    pages: list[ParsedPage] = []
    for idx, text, tables_md in raw_pages:
        cleaned_lines: list[str] = []
        non_empty = [ln for ln in text.splitlines() if ln.strip()]
        n_non_empty = len(non_empty)
        for pos, line in enumerate(non_empty):
            stripped = line.strip()
            if pos < 2 and stripped in repeated_headers:
                continue
            if pos >= max(0, n_non_empty - 2) and stripped in repeated_footers:
                continue
            if _is_noise_line(stripped):
                continue
            cleaned_lines.append(line)
        cleaned_text = "\n".join(cleaned_lines).strip()
        if tables_md:
            table_block = "\n\n".join(f"[Table]\n{t}" for t in tables_md)
            cleaned_text = (
                f"{cleaned_text}\n\n{table_block}".strip() if cleaned_text else table_block
            )
        if len(raw_pages) > 1 and len("".join(cleaned_text.split())) < 15 and not tables_md:
            continue
        pages.append(
            ParsedPage(
                page_number=idx,
                text=cleaned_text,
                tables=tables_md,
                used_ocr=(idx in ocr_used_pages),
            )
        )
    return pages


def parse_docx(data: bytes) -> list[ParsedPage]:
    """Extract paragraphs (tracking headings) and tables from a DOCX file."""
    from docx import Document as DocxDocument

    doc = DocxDocument(io.BytesIO(data))
    sections: list[ParsedPage] = []
    current_title: str | None = None
    buffer: list[str] = []
    page_num = 1

    def _flush() -> None:
        nonlocal page_num
        if buffer:
            sections.append(
                ParsedPage(
                    page_number=page_num,
                    text="\n".join(buffer).strip(),
                    section_title=current_title,
                )
            )
            page_num += 1
            buffer.clear()

    for para in doc.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            _flush()
            current_title = txt
            buffer.append(f"## {txt}")
        else:
            buffer.append(txt)

    for table in doc.tables:
        rows_text: list[str] = []
        headers = [cell.text.strip() for cell in table.rows[0].cells] if table.rows else []
        for r_idx, row in enumerate(table.rows):
            vals = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if r_idx == 0:
                rows_text.append(" | ".join(vals))
                rows_text.append(" | ".join(["---"] * len(vals)))
            elif headers and len(headers) == len(vals):
                pairs = [f"{h}: {v}" for h, v in zip(headers, vals, strict=False)]
                rows_text.append(" | ".join(pairs))
            else:
                rows_text.append(" | ".join(vals))
        if rows_text:
            buffer.append("\n".join(rows_text))

    _flush()
    if not sections:
        sections.append(ParsedPage(page_number=1, text=""))
    return sections


def _rows_to_page(
    headers: list[str],
    rows: list[list[object]],
    sheet_name: str,
    page_number: int,
) -> ParsedPage:
    """Convert tabular rows into readable text plus a summary."""
    lines: list[str] = [
        f"Sheet: {sheet_name}",
        f"Summary: {len(rows)} rows, {len(headers)} columns ({', '.join(headers)}).",
    ]
    # Compute numeric totals if possible
    totals: list[str] = []
    for col_idx, col_name in enumerate(headers):
        nums: list[float] = []
        for r in rows:
            val = r[col_idx] if col_idx < len(r) else None
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                nums.append(float(val))
        if nums and len(nums) == len(rows):
            totals.append(f"{col_name} total={sum(nums):.2f}")
    if totals:
        lines.append("Numeric totals: " + "; ".join(totals[:6]))

    lines.append("")
    for r in rows:
        row_parts = [
            f"{h}: {r[i] if i < len(r) and r[i] is not None else ''}" for i, h in enumerate(headers)
        ]
        lines.append(" | ".join(row_parts))

    table_block = "\n".join(lines)
    return ParsedPage(
        page_number=page_number,
        text=table_block,
        section_title=sheet_name,
        tables=[table_block],
    )


def parse_xlsx(data: bytes) -> list[ParsedPage]:
    """Parse an Excel workbook sheet by sheet."""
    try:
        import pandas as pd

        excel = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")
        pages: list[ParsedPage] = []
        for idx, sheet in enumerate(excel.sheet_names, start=1):
            df = excel.parse(sheet).dropna(how="all").fillna("")
            headers = [str(c) for c in df.columns]
            rows = df.values.tolist()
            pages.append(_rows_to_page(headers, rows, str(sheet), idx))
        return pages or [ParsedPage(page_number=1, text="")]
    except ImportError:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        pages = []
        for idx, sheet in enumerate(wb.sheetnames, start=1):
            ws = wb[sheet]
            all_rows = [list(r) for r in ws.iter_rows(values_only=True)]
            if not all_rows:
                pages.append(ParsedPage(page_number=idx, text="", section_title=sheet))
                continue
            headers = [str(c or f"col_{i}") for i, c in enumerate(all_rows[0])]
            data_rows = [r for r in all_rows[1:] if any(v is not None for v in r)]
            pages.append(_rows_to_page(headers, data_rows, sheet, idx))
        return pages or [ParsedPage(page_number=1, text="")]


def parse_csv(data: bytes) -> list[ParsedPage]:
    """Parse a CSV file into a structured table page."""
    import csv

    text = data.decode("utf-8", errors="replace")
    reader = list(csv.reader(io.StringIO(text)))
    if not reader:
        return [ParsedPage(page_number=1, text="", section_title="CSV Table")]
    headers = [str(c) for c in reader[0]]
    rows: list[list[object]] = []
    for row in reader[1:]:
        parsed_row: list[object] = []
        for cell in row:
            try:
                parsed_row.append(float(cell) if "." in cell else int(cell))
            except ValueError:
                parsed_row.append(cell)
        rows.append(parsed_row)
    return [_rows_to_page(headers, rows, "CSV Table", 1)]


def parse_text(data: bytes) -> list[ParsedPage]:
    """Parse plain text or Markdown into logical sections."""
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        content = data.decode("latin-1", errors="replace")

    lines = content.splitlines()
    pages: list[ParsedPage] = []
    current_title: str | None = None
    buf: list[str] = []
    page_num = 1

    for line in lines:
        if line.startswith("#"):
            if buf:
                pages.append(
                    ParsedPage(
                        page_number=page_num,
                        text="\n".join(buf).strip(),
                        section_title=current_title,
                    )
                )
                page_num += 1
                buf.clear()
            current_title = line.lstrip("#").strip()
        buf.append(line)

    if buf or not pages:
        pages.append(
            ParsedPage(
                page_number=page_num,
                text="\n".join(buf).strip(),
                section_title=current_title,
            )
        )
    return pages


def parse_pptx(data: bytes) -> list[ParsedPage]:
    """Extract slide text and tables from a PPTX archive using standard XML parsing."""
    import xml.etree.ElementTree as ET
    import zipfile

    pages: list[ParsedPage] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        slide_names = [
            n
            for n in zf.namelist()
            if re.match(r"^ppt/slides/slide\d+\.xml$", n)
        ]
        slide_names.sort(
            key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1))  # type: ignore[union-attr]
        )
        for idx, sname in enumerate(slide_names, start=1):
            raw_xml = zf.read(sname)
            root = ET.fromstring(raw_xml)
            texts = [
                elem.text.strip()
                for elem in root.iter()
                if elem.tag.endswith("}t") and elem.text and elem.text.strip()
            ]
            slide_text = "\n".join(texts).strip()
            title = texts[0][:120] if texts else f"Slide {idx}"
            pages.append(ParsedPage(page_number=idx, text=slide_text, section_title=title))
    return pages or [ParsedPage(page_number=1, text="", section_title="Slide 1")]


def parse_document(
    data: bytes, filename: str, mime: str, on_page: Any | None = None
) -> list[ParsedPage]:
    """Dispatch document parsing by file extension or MIME type."""
    ext = Path(filename).suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".webp"} or mime.startswith("image/"):
        return [ParsedPage(page_number=1, text="", section_title=filename)]
    if ext == ".pdf" or mime == "application/pdf":
        return parse_pdf(data, on_page=on_page)
    if ext == ".docx" or "wordprocessingml" in mime:
        return parse_docx(data)
    if ext == ".pptx" or "presentationml" in mime:
        return parse_pptx(data)
    if ext in {".xlsx", ".xls"} or "spreadsheetml" in mime:
        return parse_xlsx(data)
    if ext == ".csv" or mime == "text/csv":
        return parse_csv(data)
    if ext in {".txt", ".md", ".markdown"} or mime.startswith("text/"):
        return parse_text(data)
    raise ValueError(f"Unsupported file type: {filename} ({mime})")
