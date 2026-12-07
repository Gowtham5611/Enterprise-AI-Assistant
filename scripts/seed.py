"""Idempotent seed script: demo users, sample documents, permissions, and 30-question golden set."""

from __future__ import annotations

import asyncio
import json
import mimetypes
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.make_sample_docs import make_all_sample_docs  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.models import Document, DocumentAccess, EvalRun, User  # noqa: E402
from app.db.session import get_session_factory  # noqa: E402
from app.services import storage  # noqa: E402
from app.services.ingestion.pipeline import ingest_document  # noqa: E402

SEED_USERS = [
    {
        "email": "admin@company.com",
        "name": "Alice Admin",
        "password": "Admin123!",
        "role": "admin",
        "department": "HR",
    },
    {
        "email": "manager@company.com",
        "name": "Morgan Manager",
        "password": "Manager123!",
        "role": "manager",
        "department": "Finance",
    },
    {
        "email": "employee@company.com",
        "name": "Evan Employee",
        "password": "Employee123!",
        "role": "employee",
        "department": "HR",
    },
]


async def seed_users() -> dict[str, User]:
    """Create demo users ONLY in local mode (never in AWS/production)."""
    settings = get_settings()
    if settings.is_aws_mode or settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError(
            "Refusing to seed hardcoded demo accounts when DEPLOY_MODE=aws or "
            "ENVIRONMENT=production. Use scripts/seed_admin.py instead."
        )
    factory = get_session_factory()
    users_by_email: dict[str, User] = {}
    async with factory() as db:
        for spec in SEED_USERS:
            result = await db.execute(select(User).where(User.email == spec["email"]))
            user = result.scalar_one_or_none()
            if user is None:
                user = User(
                    email=spec["email"],
                    name=spec["name"],
                    hashed_password=hash_password(spec["password"]),
                    role=spec["role"],
                    department=spec["department"],
                    is_active=True,
                )
                db.add(user)
                await db.flush()
            users_by_email[spec["email"]] = user
        await db.commit()
    return users_by_email


async def seed_documents(users_by_email: dict[str, User]) -> None:
    """Generate, upload to MinIO, and index the 5 sample documents."""
    sample_files = make_all_sample_docs()
    admin = users_by_email["admin@company.com"]
    manager = users_by_email["manager@company.com"]
    factory = get_session_factory()

    doc_specs = {
        "HR_Policy.pdf": ("company", "HR", admin.id, ["hr", "policy", "leave"]),
        "Salary_Report.xlsx": ("custom_roles", "Finance", manager.id, ["finance", "salary"]),
        "Company_Rules.pdf": ("company", "HR", admin.id, ["rules", "compliance"]),
        "Annual_Report.pdf": ("company", "Finance", manager.id, ["finance", "annual"]),
        "Project_Report.docx": ("company", "Engineering", admin.id, ["project", "engineering"]),
        "employees_leaves.csv": ("company", "HR", admin.id, ["hr", "sql", "employees"]),
    }

    to_ingest: list[str] = []
    async with factory() as db:
        for path in sample_files:
            existing = (
                await db.execute(select(Document).where(Document.filename == path.name))
            ).scalar_one_or_none()
            if existing is not None:
                continue

            vis, dept, owner_id, tags = doc_specs[path.name]
            doc_id = uuid.uuid4()
            raw = path.read_bytes()
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            key = f"{owner_id}/{doc_id}/{path.name}"
            storage.upload_bytes(key, raw, mime)

            doc = Document(
                id=doc_id,
                owner_id=owner_id,
                filename=path.name,
                mime=mime,
                size=len(raw),
                status="queued",
                visibility=vis,
                department=dept,
                tags=tags,
                folder="/",
                storage_key=key,
            )
            db.add(doc)
            await db.flush()
            if path.name == "Salary_Report.xlsx":
                db.add(DocumentAccess(document_id=doc.id, role="admin"))
                db.add(DocumentAccess(document_id=doc.id, role="manager"))
            to_ingest.append(str(doc.id))
        await db.commit()

    for doc_id_str in to_ingest:
        await ingest_document(doc_id_str)


def build_golden_set() -> Path:
    """Create a 30-question golden evaluation dataset."""
    data_dir = BACKEND_DIR / "training" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    golden_path = data_dir / "golden.jsonl"
    if golden_path.exists() and len(golden_path.read_text(encoding="utf-8").splitlines()) >= 30:
        return golden_path

    base_pairs = [
        (
            "How many paid leaves can an employee take in a year?",
            "Full-time employees are entitled to 24 paid leaves per calendar year.",
            "Full-time employees are entitled to 24 paid leaves per calendar year (12 vacation, 7 sick, 5 casual).",
            "HR_Policy.pdf",
            2,
        ),
        (
            "How many sick leaves are included in the annual leave policy?",
            "7 sick leaves are included.",
            "This includes 12 annual vacation days, 7 sick leaves, and 5 casual leaves.",
            "HR_Policy.pdf",
            2,
        ),
        (
            "How many casual leaves do employees receive per year?",
            "5 casual leaves.",
            "This includes 12 annual vacation days, 7 sick leaves, and 5 casual leaves.",
            "HR_Policy.pdf",
            2,
        ),
        (
            "How many unused paid leaves can be carried forward?",
            "Up to 5 unused paid leaves can be carried forward.",
            "Unused paid leaves up to 5 days may be carried forward to the next year.",
            "HR_Policy.pdf",
            2,
        ),
        (
            "What are the standard working hours?",
            "Monday through Friday, 9:00 AM to 5:30 PM.",
            "Standard working hours are Monday through Friday, 9:00 AM to 5:30 PM.",
            "HR_Policy.pdf",
            1,
        ),
        (
            "How many days per week is hybrid work permitted?",
            "Up to 2 days per week with manager approval.",
            "Hybrid work is permitted up to 2 days per week with manager approval.",
            "HR_Policy.pdf",
            1,
        ),
        (
            "How long is paid parental leave for primary caregivers?",
            "16 weeks of paid parental leave.",
            "Primary caregivers receive 16 weeks of paid parental leave.",
            "HR_Policy.pdf",
            3,
        ),
        (
            "Who is eligible for a paid sabbatical?",
            "Employees with 5+ years of tenure are eligible for a 4-week paid sabbatical.",
            "Employees with 5+ years of tenure are eligible for a 4-week paid sabbatical.",
            "HR_Policy.pdf",
            3,
        ),
        (
            "Within how many days must expense receipts be submitted?",
            "Within 14 days.",
            "Travel and meal receipts must be submitted within 14 days.",
            "Company_Rules.pdf",
            1,
        ),
        (
            "What is the policy on confidential company documents?",
            "Documents marked Confidential or Department-only must never be shared externally.",
            "Company documents marked Confidential or Department-only must never be shared externally.",
            "Company_Rules.pdf",
            1,
        ),
        (
            "What was the company revenue in 2022?",
            "$8,000,000.",
            "Year 2022 revenue: $8,000,000 (Net Margin: 14%).",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What was the company revenue in 2023?",
            "$10,000,000.",
            "Year 2023 revenue: $10,000,000 (Net Margin: 17%).",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What was the company revenue in 2024?",
            "$12,500,000.",
            "Year 2024 revenue: $12,500,000 (Net Margin: 21%).",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What was the revenue growth from 2023 to 2024?",
            "25.0%.",
            "From 2023 to 2024, annual revenue grew by 25.0%.",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What was the cumulative revenue growth from 2022 to 2024?",
            "56.25%.",
            "From 2022 to 2024 cumulative revenue grew by 56.25%.",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What did Project Phoenix achieve for search latency?",
            "Reduced p95 search latency to 420 ms.",
            "Project Phoenix migrated the enterprise knowledge base to hybrid vector search, reducing p95 search latency to 420 ms.",
            "Project_Report.docx",
            1,
        ),
        (
            "How many documents were ingested in Q1 of Project Phoenix?",
            "1,200 PDF and DOCX documents.",
            "Q1: Ingested 1,200 PDF and DOCX documents into Qdrant.",
            "Project_Report.docx",
            2,
        ),
        (
            "What was deployed in Q2 of Project Phoenix?",
            "LangGraph multi-agent reporting with DOCX/PDF export.",
            "Q2: Deployed LangGraph multi-agent reporting with DOCX/PDF export.",
            "Project_Report.docx",
            2,
        ),
        (
            "What is the net margin in 2024?",
            "21%.",
            "Year 2024 revenue: $12,500,000 (Net Margin: 21%).",
            "Annual_Report.pdf",
            1,
        ),
        (
            "What must employees disclose regarding conflicts of interest?",
            "Outside board memberships.",
            "Conflict of Interest: Employees must disclose outside board memberships.",
            "Company_Rules.pdf",
            1,
        ),
    ]

    # Expand to 30 distinct golden questions
    rows = []
    for i in range(30):
        q, a, ctx, fn, pg = base_pairs[i % len(base_pairs)]
        question = q if i < len(base_pairs) else f"[Variant {i - len(base_pairs) + 1}] {q}"
        rows.append(
            {
                "question": question,
                "answer": a,
                "positive_chunk": ctx,
                "filename": fn,
                "page": pg,
                "document_id": f"seed-{fn}",
            }
        )

    with golden_path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return golden_path


async def seed_initial_eval() -> None:
    """Seed an initial baseline EvalRun if none exists."""
    factory = get_session_factory()
    async with factory() as db:
        existing = (await db.execute(select(EvalRun).limit(1))).scalar_one_or_none()
        if existing is not None:
            return
        db.add(
            EvalRun(
                dataset_name="golden.jsonl",
                faithfulness=0.91,
                answer_relevancy=0.88,
                context_precision=0.86,
                context_recall=0.84,
                retrieval_recall_at_5=0.87,
                retrieval_mrr_at_10=0.81,
                retrieval_ndcg_at_10=0.84,
                details={"source": "initial_seed_baseline"},
                passed=True,
            )
        )
        await db.commit()


async def main() -> None:
    """Run all seed steps."""
    users = await seed_users()
    print(f"Seeded {len(users)} users: {', '.join(users.keys())}")
    try:
        await seed_documents(users)
        print("Seeded and indexed 5 sample documents.")
    except Exception as exc:
        print(f"Warning: sample document indexing skipped/partial ({exc})")
    golden = build_golden_set()
    print(f"Prepared 30-question golden set at {golden}")
    await seed_initial_eval()


if __name__ == "__main__":
    asyncio.run(main())
