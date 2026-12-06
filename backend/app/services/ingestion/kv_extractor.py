"""Page-level indexing, verbatim-grounded Key-Value records, and document-derived glossary."""

from __future__ import annotations

import hashlib
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from app.core.logging import get_logger
from app.services.ingestion.chunker import DocumentChunk
from app.services.ingestion.parsers import ParsedPage

logger = get_logger(__name__)

_CACHE_DIR = Path(__file__).resolve().parents[3] / ".qdrant_data"
_KV_CACHE_PATH = _CACHE_DIR / "kv_cache.json"
_GLOSSARY_PATH = _CACHE_DIR / "glossary.json"

# Match alphanumeric IDs (e.g. 1bm23ai067, FR-6), emails, and words
_ID_OR_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{4,}\b"
)
_GLOSSARY_PAREN_RE = re.compile(
    r"\b([A-Z][A-Za-z&/\- ]{4,60}?)\s*\(([A-Z][A-Z0-9\-]{1,12})\)"
)
_GLOSSARY_COLON_RE = re.compile(
    r"\b([A-Z][A-Z0-9\-]{1,12})\s*[:\-]\s*([A-Za-z][A-Za-z0-9 ,/&\-]{3,60})"
)
_KV_LINE_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 /()\-]{1,40})\s*[:\-]\s*(.{2,120})\s*$")


def _norm_ws(text: str) -> str:
    return " ".join(text.lower().split())


def extract_identifiers(text: str) -> list[str]:
    """Extract emails and mixed alphanumeric IDs (e.g. 1bm23ai067) intact."""
    return [m.group(0).lower() for m in _ID_OR_EMAIL_RE.finditer(text or "")]


def fuzzy_token_score(query: str, text: str) -> float:
    """Compute case-insensitive exact-identifier + fuzzy name-token overlap score."""
    if not query or not text:
        return 0.0
    tl = text.lower()
    score = 0.0
    # Exact alphanumeric ID or email match gets strong boost
    for ident in extract_identifiers(query):
        if ident in tl:
            score += 0.35

    q_tokens = [t for t in re.findall(r"[a-z0-9]{4,}", query.lower())]
    if not q_tokens:
        return score
    t_tokens = set(re.findall(r"[a-z0-9]{4,}", tl))
    if not t_tokens:
        return score

    hits = 0.0
    for qt in q_tokens:
        if qt in t_tokens:
            hits += 1.0
        elif any(SequenceMatcher(None, qt, tt).ratio() >= 0.80 for tt in t_tokens):
            hits += 0.75
    return score + 0.15 * (hits / len(q_tokens))


def build_and_save_glossary(pages: list[ParsedPage]) -> dict[str, str]:
    """Extract abbreviation <-> expansion pairs from document text and persist glossary."""
    glossary: dict[str, str] = {}
    if _GLOSSARY_PATH.exists():
        try:
            loaded = json.loads(_GLOSSARY_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                glossary.update({str(k): str(v) for k, v in loaded.items()})
        except Exception:
            pass

    for p in pages:
        for m in _GLOSSARY_PAREN_RE.finditer(p.text):
            full_form = " ".join(m.group(1).split())
            abbr = m.group(2).strip()
            if 2 <= len(abbr) <= 12 and len(full_form.split()) >= 2:
                glossary[abbr.lower()] = full_form
        for m in _GLOSSARY_COLON_RE.finditer(p.text):
            abbr = m.group(1).strip()
            val = " ".join(m.group(2).split())
            # Only treat as expansion if value starts with words, not just a single ID
            if 2 <= len(abbr) <= 10 and len(val.split()) >= 2 and not val[0].isdigit():
                glossary.setdefault(abbr.lower(), val)

    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _GLOSSARY_PATH.write_text(json.dumps(glossary, indent=2), encoding="utf-8")
    except Exception:
        pass
    return glossary


def expand_query_with_glossary(query: str) -> str:
    """Expand abbreviations/terms in `query` using the document-derived glossary."""
    if not _GLOSSARY_PATH.exists():
        return query
    try:
        glossary = json.loads(_GLOSSARY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return query
    if not isinstance(glossary, dict) or not glossary:
        return query

    ql = query.lower()
    additions: list[str] = []
    for abbr, full_form in glossary.items():
        if re.search(rf"\b{re.escape(abbr)}\b", ql):
            if full_form.lower() not in ql:
                additions.append(full_form)
        elif full_form.lower() in ql and abbr not in ql:
            additions.append(abbr)
        if len(additions) >= 4:
            break
    return f"{query} {' '.join(additions)}".strip() if additions else query


def _load_kv_cache() -> dict[str, list[dict[str, Any]]]:
    if _KV_CACHE_PATH.exists():
        try:
            data = json.loads(_KV_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_kv_cache(cache: dict[str, list[dict[str, Any]]]) -> None:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _KV_CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
    except Exception:
        pass


def _deterministic_kv_records(pages: list[ParsedPage]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for p in pages[:5]:
        for line in p.text.splitlines():
            m = _KV_LINE_RE.match(line)
            if m:
                attr, val = m.group(1).strip(), m.group(2).strip()
                records.append(
                    {
                        "entity": "document",
                        "attribute": attr,
                        "value": val,
                        "page": p.page_number,
                        "quote": line.strip(),
                    }
                )
            # Capture inline person + ID/email lines (e.g. "Eshan Gowda D K (1BM23AI067)")
            ids = extract_identifiers(line)
            if ids and len(line.strip()) <= 160:
                records.append(
                    {
                        "entity": line.strip().split(",")[0][:60],
                        "attribute": "identifier",
                        "value": ", ".join(ids),
                        "page": p.page_number,
                        "quote": line.strip(),
                    }
                )
    return records[:40]


async def extract_kv_records(
    pages: list[ParsedPage],
    llm: Any | None = None,
) -> list[dict[str, Any]]:
    """Extract verbatim-verified {entity, attribute, value, page, quote} records."""
    if not pages:
        return []
    front_text = "\n\n".join(
        f"[Page {p.page_number}]\n{p.text[:3000]}" for p in pages[:4]
    )
    cache_key = hashlib.sha256(front_text.encode("utf-8", errors="ignore")).hexdigest()[:16]
    cache = _load_kv_cache()
    if cache_key in cache:
        raw_records = cache[cache_key]
    elif llm is not None and getattr(llm, "model_name", "") != "mock-llm":
        prompt = (
            "Extract structured key-value facts from these document pages as a JSON array of "
            "objects: [{\"entity\": \"...\", \"attribute\": \"...\", \"value\": \"...\", "
            "\"page\": 1, \"quote\": \"exact substring from page\"}]. "
            "Include authors, IDs/USNs, emails, affiliations, guide/supervisor, dates, "
            "datasets, models, and key metrics. Output JSON array only.\n\n"
            f"{front_text[:9000]}"
        )
        try:
            resp = await llm.generate(
                "You extract verbatim-grounded key-value facts as JSON.", prompt
            )
            cleaned = resp.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            parsed = json.loads(cleaned)
            raw_records = parsed if isinstance(parsed, list) else []
            raw_records.extend(_deterministic_kv_records(pages))
            cache[cache_key] = raw_records
            _save_kv_cache(cache)
        except Exception as exc:
            logger.warning("kv_llm_extract_failed", error=str(exc))
            raw_records = _deterministic_kv_records(pages)
    else:
        raw_records = _deterministic_kv_records(pages)

    # Strict verbatim quote verification against page text
    page_map = {p.page_number: _norm_ws(p.text) for p in pages}
    all_norm = " ".join(page_map.values())
    verified: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        ent = str(rec.get("entity", "")).strip()
        attr = str(rec.get("attribute", "")).strip()
        val = str(rec.get("value", "")).strip()
        quote = str(rec.get("quote", "")).strip()
        page_num = int(rec.get("page") or 1)
        if not (ent and attr and val and quote):
            continue
        nq = _norm_ws(quote)
        target_text = page_map.get(page_num, all_norm)
        if nq not in target_text and nq not in all_norm:
            continue
        sig = (ent.lower(), attr.lower(), val.lower())
        if sig in seen:
            continue
        seen.add(sig)
        verified.append(
            {
                "entity": ent,
                "attribute": attr,
                "value": val,
                "page": page_num,
                "quote": quote,
            }
        )
    return verified


async def build_page_kv_table_chunks(
    pages: list[ParsedPage],
    *,
    document_id: str,
    filename: str,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
    llm: Any | None = None,
) -> tuple[list[DocumentChunk], dict[str, int]]:
    """Build page records, table chunks, verbatim-grounded KV chunks, and glossary."""
    build_and_save_glossary(pages)
    kv_records = await extract_kv_records(pages, llm=llm)

    extra: list[DocumentChunk] = []
    idx = start_chunk_index

    # 1. Page-level records (for metadata & whole-page retrieval)
    for p in pages:
        if not p.text.strip():
            continue
        header = f"[{filename} | p.{p.page_number} | Page Record]"
        extra.append(
            DocumentChunk(
                document_id=document_id,
                filename=filename,
                page=p.page_number,
                section_title=p.section_title or f"Page {p.page_number}",
                chunk_index=idx,
                text=f"{header}\n{p.text[:6000]}",
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                chunk_type="page",
            )
        )
        idx += 1

    # 2. Dedicated table chunks
    table_count = 0
    for p in pages:
        for t_i, tbl_md in enumerate(p.tables or [], start=1):
            table_count += 1
            header = f"[{filename} | p.{p.page_number} | Table {t_i}]"
            extra.append(
                DocumentChunk(
                    document_id=document_id,
                    filename=filename,
                    page=p.page_number,
                    section_title=f"Table {t_i} (p.{p.page_number})",
                    chunk_index=idx,
                    text=f"{header}\n{tbl_md[:4000]}",
                    department=department,
                    visibility=visibility,
                    allowed_roles=allowed_roles,
                    owner_id=owner_id,
                    chunk_type="table",
                )
            )
            idx += 1

    # 3. Verbatim-verified KV chunks
    for rec in kv_records:
        header = f"[{filename} | p.{rec['page']} | Key-Value Record]"
        text = (
            f"{header}\n"
            f"Entity: {rec['entity']} | {rec['attribute']}: {rec['value']}\n"
            f"Evidence: \"{rec['quote']}\""
        )
        extra.append(
            DocumentChunk(
                document_id=document_id,
                filename=filename,
                page=rec["page"],
                section_title=f"KV: {rec['entity']}",
                chunk_index=idx,
                text=text,
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                chunk_type="kv",
            )
        )
        idx += 1

    counts = {
        "pages": len(pages),
        "tables": table_count,
        "kv_records": len(kv_records),
    }
    return extra, counts
