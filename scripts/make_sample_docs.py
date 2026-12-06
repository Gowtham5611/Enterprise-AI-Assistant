"""Generate the 5 realistic sample enterprise documents for demo and evaluation."""

from __future__ import annotations

import io
from pathlib import Path

import fitz
import openpyxl
from docx import Document as DocxDocument

SAMPLE_DIR = Path(__file__).resolve().parents[1] / "sample_docs"


def _make_pdf(path: Path, pages: list[tuple[str, str]]) -> None:
    doc = fitz.open()
    for title, body in pages:
        page = doc.new_page()
        text = f"{title}\n\n{body}"
        page.insert_textbox(fitz.Rect(50, 50, 550, 750), text, fontsize=11)
    doc.save(path)


def make_all_sample_docs(output_dir: Path = SAMPLE_DIR) -> list[Path]:
    """Create all 5 sample documents and return their file paths."""
    output_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []

    # 1. HR_Policy.pdf
    hr_path = output_dir / "HR_Policy.pdf"
    _make_pdf(
        hr_path,
        [
            (
                "Enterprise HR Policy - Section 1: Overview & Work Hours",
                "Standard working hours are Monday through Friday, 9:00 AM to 5:30 PM. "
                "Hybrid work is permitted up to 2 days per week with manager approval.",
            ),
            (
                "Enterprise HR Policy - Section 2: Annual Leave Entitlement",
                "Full-time employees are entitled to 24 paid leaves per calendar year. "
                "This includes 12 annual vacation days, 7 sick leaves, and 5 casual leaves. "
                "Unused paid leaves up to 5 days may be carried forward to the next year.",
            ),
            (
                "Enterprise HR Policy - Section 3: Parental & Sabbatical Leave",
                "Primary caregivers receive 16 weeks of paid parental leave. "
                "Employees with 5+ years of tenure are eligible for a 4-week paid sabbatical.",
            ),
        ],
    )
    files.append(hr_path)

    # 2. Salary_Report.xlsx (restricted to Finance / HR)
    sal_path = output_dir / "Salary_Report.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Compensation_2025"
    ws.append(["Department", "Role", "Headcount", "Average_Salary_USD", "Total_Payroll_USD"])
    ws.append(["Engineering", "Senior Engineer", 12, 145000, 1740000])
    ws.append(["Finance", "Financial Analyst", 5, 110000, 550000])
    ws.append(["HR", "HR Business Partner", 4, 102000, 408000])
    ws.append(["Executive", "VP / Director", 3, 220000, 660000])
    wb.save(sal_path)
    files.append(sal_path)

    # 3. Company_Rules.pdf
    rules_path = output_dir / "Company_Rules.pdf"
    _make_pdf(
        rules_path,
        [
            (
                "Company Rules & Code of Conduct",
                "1. Information Security: Company documents marked Confidential or Department-only "
                "must never be shared externally.\n"
                "2. Expense Reimbursement: Travel and meal receipts must be submitted within 14 days.\n"
                "3. Conflict of Interest: Employees must disclose outside board memberships.",
            ),
        ],
    )
    files.append(rules_path)

    # 4. Annual_Report.pdf
    annual_path = output_dir / "Annual_Report.pdf"
    _make_pdf(
        annual_path,
        [
            (
                "Annual Financial Report FY2024",
                "Executive Summary: The company achieved strong multi-year revenue expansion "
                "driven by enterprise AI adoption and cloud subscriptions.\n\n"
                "Multi-Year Revenue Table:\n"
                "Year 2022 revenue: $8,000,000 (Net Margin: 14%)\n"
                "Year 2023 revenue: $10,000,000 (Net Margin: 17%)\n"
                "Year 2024 revenue: $12,500,000 (Net Margin: 21%)\n\n"
                "From 2023 to 2024, annual revenue grew by 25.0%, and from 2022 to 2024 "
                "cumulative revenue grew by 56.25%.",
            ),
        ],
    )
    files.append(annual_path)

    # 5. Project_Report.docx
    proj_path = output_dir / "Project_Report.docx"
    doc = DocxDocument()
    doc.add_heading("Project Phoenix Delivery Report", level=1)
    doc.add_paragraph(
        "Project Phoenix migrated the enterprise knowledge base to hybrid vector search "
        "with cross-encoder reranking, reducing p95 search latency to 420 ms."
    )
    doc.add_heading("Key Milestones", level=2)
    doc.add_paragraph("Q1: Ingested 1,200 PDF and DOCX documents into Qdrant.")
    doc.add_paragraph("Q2: Deployed LangGraph multi-agent reporting with DOCX/PDF export.")
    buf = io.BytesIO()
    doc.save(buf)
    proj_path.write_bytes(buf.getvalue())
    files.append(proj_path)

    # 6. employees_leaves.csv (Text-to-SQL sample dataset)
    csv_path = output_dir / "employees_leaves.csv"
    csv_path.write_text(
        "employee,department,salary,paid_leaves\n"
        "Alice,HR,90000,24\n"
        "Bob,HR,95000,24\n"
        "Charlie,Engineering,130000,22\n"
        "Diana,Finance,110000,20\n",
        encoding="utf-8",
    )
    files.append(csv_path)

    return files


def make_large_corpus(output_dir: Path = SAMPLE_DIR / "corpus_50", count: int = 55) -> list[Path]:
    """Generate a 50+ document synthetic corpus across HR, Finance, IT, Legal, and Projects."""
    output_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    departments = ["HR", "Finance", "IT", "Legal", "Projects"]

    for idx in range(1, count + 1):
        dept = departments[(idx - 1) % len(departments)]
        if idx % 5 == 0:
            # Multi-row XLSX spreadsheet
            p = output_dir / f"{dept}_Budget_{idx:02d}.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = f"{dept}_Q{((idx - 1) % 4) + 1}"
            ws.append(["Category", "Allocated_USD", "Spent_USD", "Variance_Pct"])
            alloc = 100000 + idx * 2500
            spent = int(alloc * 0.88)
            ws.append(["Operations", alloc, spent, -12.0])
            ws.append(["Tooling", 25000 + idx * 500, 22000 + idx * 400, -10.5])
            wb.save(p)
            created.append(p)
        elif idx % 4 == 0:
            # DOCX project/legal brief
            p = output_dir / f"{dept}_Brief_{idx:02d}.docx"
            doc = DocxDocument()
            doc.add_heading(f"{dept} Operational Standard #{idx}", level=1)
            doc.add_paragraph(
                f"Policy code {dept[:2].upper()}-{100 + idx}: Mandatory SLA target is "
                f"{99 + (idx % 2) * 0.5}% uptime with {12 + (idx % 10)} days review cycle."
            )
            if idx % 8 == 0:
                doc.add_paragraph(
                    "Note: This supersedes the outdated 2022 policy which allowed 30-day reviews."
                )
            buf = io.BytesIO()
            doc.save(buf)
            p.write_bytes(buf.getvalue())
            created.append(p)
        elif idx % 3 == 0:
            # Markdown policy
            p = output_dir / f"{dept}_Runbook_{idx:02d}.md"
            p.write_text(
                f"# {dept} Guideline {idx}\n\n"
                f"Approval threshold for {dept} requests #{idx} is ${5000 + idx * 100:,}.\n"
                f"Escalation contact SLA is {2 + (idx % 5)} business hours.\n",
                encoding="utf-8",
            )
            created.append(p)
        else:
            # PDF policy / report
            p = output_dir / f"{dept}_Policy_{idx:02d}.pdf"
            _make_pdf(
                p,
                [
                    (
                        f"{dept} Policy Document #{idx}",
                        f"Section {idx}.1: All {dept} personnel must complete compliance "
                        f"training module {dept[:2].upper()}-{idx} within {15 + (idx % 15)} days. "
                        f"Annual budget cap for initiative {idx} is ${20000 + idx * 1000:,}.",
                    )
                ],
            )
            created.append(p)
    return created


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--large", action="store_true")
    args = parser.parse_args()
    created = make_all_sample_docs()
    if args.large:
        created.extend(make_large_corpus())
    print(f"Generated {len(created)} sample documents in {SAMPLE_DIR}")
