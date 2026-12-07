"""Text-to-SQL service: CSV/XLSX ingestion, sqlglot AST validation, and read-only execution."""

from __future__ import annotations

import io
import json
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from app.core.logging import get_logger
from app.db.models import User

logger = get_logger(__name__)

DATASETS_DB_PATH = Path(__file__).resolve().parents[3] / ".qdrant_data" / "datasets.db"
REGISTRY_PATH = Path(__file__).resolve().parents[3] / ".qdrant_data" / "dataset_registry.json"

_FORBIDDEN_SQL_TOKENS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|detach|pragma|vacuum|reindex)\b",
    re.I,
)


def _load_registry() -> list[dict[str, Any]]:
    if REGISTRY_PATH.exists():
        try:
            data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            pass
    return []


def _save_registry(items: list[dict[str, Any]]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _safe_col_name(col: str, idx: int) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", str(col).strip().lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"col_{idx}_{cleaned}"
    return cleaned[:48]


def register_tabular_dataset(
    raw_bytes: bytes,
    *,
    dataset_id: str,
    filename: str,
    owner_id: str,
    department: str,
    visibility: str,
    allowed_roles: list[str] | None = None,
) -> dict[str, Any]:
    """Load CSV or XLSX bytes into a dedicated SQLite table and store schema metadata."""
    import pandas as pd

    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        df = pd.read_csv(io.BytesIO(raw_bytes))
    elif ext in {".xlsx", ".xls"}:
        df = pd.read_excel(io.BytesIO(raw_bytes))
    else:
        raise ValueError(f"Unsupported dataset format: {ext}")

    df = df.dropna(how="all")
    col_map = {c: _safe_col_name(str(c), i) for i, c in enumerate(df.columns)}
    df = df.rename(columns=col_map)

    short_id = re.sub(r"[^a-z0-9]", "", dataset_id.lower())[:12] or uuid.uuid4().hex[:12]
    table_name = f"ds_{short_id}"

    DATASETS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATASETS_DB_PATH) as conn:
        df.to_sql(table_name, conn, if_exists="replace", index=False)

    columns = [
        {"name": str(c), "dtype": str(df[c].dtype), "description": f"Column {c} from {filename}"}
        for c in df.columns
    ]
    meta = {
        "id": dataset_id,
        "name": filename,
        "table_name": table_name,
        "owner_id": owner_id,
        "department": department,
        "visibility": visibility,
        "allowed_roles": allowed_roles or [],
        "row_count": int(len(df)),
        "columns": columns,
    }
    reg = [r for r in _load_registry() if r.get("id") != dataset_id]
    reg.append(meta)
    _save_registry(reg)
    return meta


def list_accessible_datasets(user: User) -> list[dict[str, Any]]:
    """Filter registered datasets using the same RBAC visibility rules as documents."""
    reg = _load_registry()
    if user.role == "admin":
        return reg
    out: list[dict[str, Any]] = []
    uid = str(user.id)
    for ds in reg:
        vis = ds.get("visibility", "private")
        if vis == "company":
            out.append(ds)
        elif vis == "department" and ds.get("department") == user.department:
            out.append(ds)
        elif ds.get("owner_id") == uid:
            out.append(ds)
        elif vis == "custom_roles" and (
            user.role in ds.get("allowed_roles", []) or uid in ds.get("allowed_roles", [])
        ):
            out.append(ds)
    return out


def validate_select_sql(sql: str, allowed_tables: set[str], max_limit: int = 100) -> str:
    """Strictly validate SQL via sqlglot AST: single SELECT, allow-listed tables, LIMIT."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query")
    if ";" in cleaned or "--" in cleaned or "/*" in cleaned:
        raise ValueError("SQL comments or multi-statement queries are forbidden")
    if _FORBIDDEN_SQL_TOKENS.search(cleaned):
        raise ValueError("Write, DDL, or administrative SQL statements are forbidden")

    parsed = sqlglot.parse(cleaned, read="sqlite")
    if len(parsed) != 1 or parsed[0] is None:
        raise ValueError("Exactly one SELECT statement is required")

    tree = parsed[0]
    if not isinstance(tree, exp.Select):
        raise ValueError("Only SELECT queries are permitted")

    # Reject any write/command nodes anywhere in AST and verify all tables are allow-listed
    for node in tree.walk():
        if isinstance(
            node, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create, exp.Command)
        ):
            raise ValueError(f"Disallowed SQL operation: {type(node).__name__}")
        if isinstance(node, exp.Table):
            tname = (node.name or "").strip()
            if tname not in allowed_tables:
                raise ValueError(f"Access denied or unknown table: {tname}")

    if tree.args.get("limit") is None:
        tree = tree.limit(max_limit)
    return tree.sql(dialect="sqlite")


def execute_readonly_sql(sql: str, allowed_tables: set[str]) -> dict[str, Any]:
    """Validate and execute a read-only SELECT query against the datasets SQLite DB."""
    safe_sql = validate_select_sql(sql, allowed_tables)
    if not DATASETS_DB_PATH.exists():
        raise FileNotFoundError("No datasets database initialized")

    uri = f"file:{DATASETS_DB_PATH.as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=2.0) as conn:
        cur = conn.execute(safe_sql)
        cols = [d[0] for d in (cur.description or [])]
        rows = [list(r) for r in cur.fetchmany(100)]
    return {"sql": safe_sql, "columns": cols, "rows": rows}


def is_data_query(question: str, datasets: list[dict[str, Any]]) -> bool:
    """Route tabular/SQL questions to Text-to-SQL when accessible datasets exist."""
    if not datasets:
        return False
    q = question.lower()
    data_kws = (
        "average salary",
        "avg salary",
        "total salary",
        "highest salary",
        "lowest salary",
        "how many employees",
        "count of employees",
        "total paid leaves",
        "average paid leave",
        "paid leave balance",
        "leave balance",
        "by department",
        "group by",
        "sql",
        "salary_report",
        "employees",
    )
    if any(kw in q for kw in data_kws):
        return True
    # Match explicit table/column names from accessible datasets
    for ds in datasets:
        if ds["name"].lower().split(".")[0] in q:
            return True
    return False


async def answer_data_question(
    question: str,
    datasets: list[dict[str, Any]],
    llm: Any,
) -> dict[str, Any] | None:
    """Generate validated SQL for a data question, execute it, and return SQL + rows + summary."""
    if not datasets:
        return None
    allowed_tables = {ds["table_name"] for ds in datasets}
    schema_desc = "\n".join(
        f"Table `{ds['table_name']}` (from {ds['name']}, {ds['row_count']} rows): "
        + ", ".join(f"{c['name']} ({c['dtype']})" for c in ds["columns"])
        for ds in datasets
    )

    if getattr(llm, "model_name", "") == "mock-llm":
        first_tbl = datasets[0]["table_name"]
        raw_sql = f"SELECT * FROM {first_tbl} LIMIT 10"
    else:
        prompt = (
            f"Available SQLite tables:\n{schema_desc}\n\n"
            f"Question: {question}\n\n"
            "Write ONE valid SQLite SELECT query to answer the question. "
            "Output ONLY the SQL query, no markdown fences or explanation."
        )
        raw_sql = (await llm.generate("You write read-only SQLite SELECT queries.", prompt)).strip()
        raw_sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", raw_sql, flags=re.I | re.S).strip()

    try:
        exec_res = execute_readonly_sql(raw_sql, allowed_tables)
    except Exception as exc:
        logger.warning("text_to_sql_failed", sql=raw_sql, error=str(exc))
        return None

    if getattr(llm, "model_name", "") == "mock-llm":
        answer = f"Executed SQL query `{exec_res['sql']}` returning {len(exec_res['rows'])} row(s)."
    else:
        ans_prompt = (
            f"Question: {question}\n"
            f"SQL executed: {exec_res['sql']}\n"
            f"Columns: {exec_res['columns']}\n"
            f"Rows: {exec_res['rows'][:20]}\n\n"
            "Write a concise, accurate answer directly from the SQL result above."
        )
        answer = (
            await llm.generate("You summarize SQL query results accurately.", ans_prompt)
        ).strip()

    return {
        "sql": exec_res["sql"],
        "columns": exec_res["columns"],
        "rows": exec_res["rows"],
        "answer": answer,
    }
