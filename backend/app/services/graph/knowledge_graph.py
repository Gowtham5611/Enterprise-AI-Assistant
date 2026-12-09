"""GraphRAG: permission-filtered entity/relation extraction, communities, and traversal."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import networkx as nx

from app.core.logging import get_logger
from app.services.ingestion.parsers import ParsedPage

logger = get_logger(__name__)

_DEFAULT_GRAPH_DIR = (
    Path(tempfile.gettempdir()) / ".qdrant_data"
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    else Path(__file__).resolve().parents[3] / ".qdrant_data"
)
GRAPH_PATH = _DEFAULT_GRAPH_DIR / "knowledge_graph.json"

ENTITY_TYPES = (
    "Person",
    "Organization",
    "Model",
    "Algorithm",
    "Dataset",
    "Metric",
    "Project",
    "Concept",
)

GRAPH_EXTRACT_SYSTEM = (
    "Extract entities and relations from the document text. Return ONLY valid JSON:\n"
    '{"entities": [{"name": str, "type": '
    '"Person|Organization|Model|Algorithm|Dataset|Metric|Project|Concept"}], '
    '"relations": [{"source": str, "target": str, "relation": str, '
    '"page": int, "quote": str}]}.\n'
    "Rules:\n"
    "- Use verbs: authored_by, guided_by, uses, evaluated_on, outperforms, reports_metric.\n"
    "- EVERY relation MUST include an exact verbatim `quote` from the text and `page` number.\n"
    "- Never invent facts or copy template placeholders."
)


def _norm_id(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9\s._-]", " ", name.lower()).split())


def _norm_ws(text: str) -> str:
    return " ".join(text.lower().split())


def load_graph() -> dict[str, Any]:
    """Load persisted graph JSON {nodes: [...], edges: [...]}."""
    if GRAPH_PATH.exists():
        try:
            data = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {"nodes": data.get("nodes", []), "edges": data.get("edges", [])}
        except Exception:
            pass
    return {"nodes": [], "edges": []}


def save_graph(data: dict[str, Any]) -> None:
    GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
    GRAPH_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def filter_verified_relations(
    raw_entities: list[dict[str, Any]],
    raw_relations: list[dict[str, Any]],
    pages: list[ParsedPage],
    *,
    document_id: str,
    filename: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep only relations whose supporting quote is verbatim-grounded in the document pages."""
    norm_pages = {p.page_number: _norm_ws(p.text) for p in pages}
    full_norm = "\n".join(norm_pages.values())

    entities: dict[str, dict[str, Any]] = {}
    for ent in raw_entities:
        if not isinstance(ent, dict):
            continue
        name = str(ent.get("name", "")).strip()
        etype = str(ent.get("type", "Concept")).strip()
        if etype not in ENTITY_TYPES:
            etype = "Concept"
        nid = _norm_id(name)
        if nid:
            entities[nid] = {"id": nid, "label": name, "type": etype, "document_ids": [document_id]}

    verified_edges: list[dict[str, Any]] = []
    for rel in raw_relations:
        if not isinstance(rel, dict):
            continue
        src = str(rel.get("source", "")).strip()
        tgt = str(rel.get("target", "")).strip()
        rtype = str(rel.get("relation", "")).strip().lower().replace(" ", "_")
        quote = str(rel.get("quote", "")).strip()
        try:
            page = int(rel.get("page", 1) or 1)
        except (TypeError, ValueError):
            page = 1

        if not src or not tgt or not rtype or len(_norm_ws(quote)) < 4:
            continue
        if _norm_ws(quote) not in norm_pages.get(page, "") and _norm_ws(quote) not in full_norm:
            continue

        s_id, t_id = _norm_id(src), _norm_id(tgt)
        if not s_id or not t_id:
            continue
        if s_id not in entities:
            entities[s_id] = {
                "id": s_id,
                "label": src,
                "type": "Concept",
                "document_ids": [document_id],
            }
        if t_id not in entities:
            entities[t_id] = {
                "id": t_id,
                "label": tgt,
                "type": "Concept",
                "document_ids": [document_id],
            }

        verified_edges.append(
            {
                "source": s_id,
                "target": t_id,
                "relation": rtype,
                "document_id": document_id,
                "filename": filename,
                "page": page,
                "quote": quote[:240],
            }
        )

    return list(entities.values()), verified_edges


async def extract_and_store_graph(
    pages: list[ParsedPage],
    *,
    document_id: str,
    filename: str,
    llm: Any | None,
) -> tuple[int, int]:
    """Extract entities/relations from key pages, verify quotes, and merge into persisted graph."""
    if llm is None or not pages:
        return 0, 0

    sample_pages = pages[:4] + pages[-3:] if len(pages) > 7 else pages
    text_block = "\n\n".join(
        f"[Page {p.page_number}]\n{p.text[:1800]}" for p in sample_pages if p.text.strip()
    )
    if not text_block:
        return 0, 0

    try:
        raw = await llm.generate(
            GRAPH_EXTRACT_SYSTEM, f"Document: {filename}\n\n{text_block}\n\nJSON:"
        )
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            return 0, 0
        parsed = json.loads(m.group(0))
        raw_entities = parsed.get("entities", []) if isinstance(parsed, dict) else []
        raw_relations = parsed.get("relations", []) if isinstance(parsed, dict) else []
    except Exception as exc:
        logger.warning("graph_extract_failed", filename=filename, error=str(exc))
        return 0, 0

    new_nodes, new_edges = filter_verified_relations(
        raw_entities, raw_relations, pages, document_id=document_id, filename=filename
    )
    if not new_nodes and not new_edges:
        return 0, 0

    graph_data = load_graph()
    # Replace prior entries for this document_id
    existing_nodes = {n["id"]: n for n in graph_data["nodes"]}
    for n in existing_nodes.values():
        n["document_ids"] = [d for d in n.get("document_ids", []) if d != document_id]
    for n in new_nodes:
        if n["id"] in existing_nodes:
            docs = set(existing_nodes[n["id"]].get("document_ids", []))
            docs.add(document_id)
            existing_nodes[n["id"]]["document_ids"] = sorted(docs)
        else:
            existing_nodes[n["id"]] = n

    kept_nodes = [n for n in existing_nodes.values() if n.get("document_ids")]
    kept_edges = [e for e in graph_data["edges"] if e.get("document_id") != document_id] + new_edges
    save_graph({"nodes": kept_nodes, "edges": kept_edges})
    return len(new_nodes), len(new_edges)


def get_permission_filtered_graph(allowed_doc_ids: set[str]) -> dict[str, Any]:
    """Return nodes, edges, and community summaries restricted to `allowed_doc_ids`."""
    data = load_graph()
    edges = [e for e in data["edges"] if e.get("document_id") in allowed_doc_ids]
    active_ids = {e["source"] for e in edges} | {e["target"] for e in edges}
    nodes = [
        {**n, "document_ids": [d for d in n.get("document_ids", []) if d in allowed_doc_ids]}
        for n in data["nodes"]
        if (set(n.get("document_ids", [])) & allowed_doc_ids) or n["id"] in active_ids
    ]

    communities: list[dict[str, Any]] = []
    if nodes and edges:
        g = nx.Graph()
        for n in nodes:
            g.add_node(n["id"], label=n["label"], type=n["type"])
        for e in edges:
            g.add_edge(e["source"], e["target"], relation=e["relation"])
        try:
            comms = list(nx.community.greedy_modularity_communities(g))
            for idx, comm in enumerate(comms[:6], start=1):
                members = [g.nodes[nid].get("label", nid) for nid in list(comm)[:8]]
                communities.append({"id": idx, "members": members, "size": len(comm)})
        except Exception:
            pass

    return {"nodes": nodes, "edges": edges, "communities": communities}


def is_relational_query(question: str, query_type: str) -> bool:
    """Route multi-hop, comparison, or global entity questions to GraphRAG."""
    if query_type == "comparison":
        return True
    q = question.lower()
    return any(
        kw in q
        for kw in (
            "across all",
            "compare",
            "who worked",
            "who authored",
            "relationship",
            "connected",
            "all models",
            "outperform",
        )
    )


def query_graph_context(allowed_doc_ids: set[str], question: str, limit: int = 12) -> str:
    """Return a concise grounded text block of matching graph relations and communities."""
    fg = get_permission_filtered_graph(allowed_doc_ids)
    if not fg["edges"]:
        return ""
    q_tokens = set(re.findall(r"[a-z0-9]{3,}", question.lower()))
    scored_edges: list[tuple[int, dict[str, Any]]] = []
    for e in fg["edges"]:
        hay = f"{e['source']} {e['target']} {e['relation']} {e['quote']}".lower()
        hits = sum(1 for t in q_tokens if t in hay)
        scored_edges.append((hits, e))
    scored_edges.sort(key=lambda x: x[0], reverse=True)
    top_edges = [e for _, e in scored_edges[:limit]]

    lines = ["[Knowledge Graph Relations]"]
    for e in top_edges:
        lines.append(
            f"- {e['source']} --({e['relation']})--> {e['target']} "
            f'[{e["filename"]}, page {e["page"]}] (quote: "{e["quote"][:120]}")'
        )
    if fg["communities"]:
        lines.append(
            "Communities: " + "; ".join(", ".join(c["members"]) for c in fg["communities"][:3])
        )
    return "\n".join(lines)
