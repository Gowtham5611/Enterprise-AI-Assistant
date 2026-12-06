# Demo Guide

## Demo Credentials
| Role | Email | Password | Department |
| :--- | :--- | :--- | :--- |
| Admin | `admin@company.com` | `Admin123!` | HR |
| Manager | `manager@company.com` | `Manager123!` | Finance |
| Employee | `employee@company.com` | `Employee123!` | HR |

## Sample Documents (Auto-Seeded)
- `HR_Policy.pdf` (Company-wide)
- `Salary_Report.xlsx` (Restricted: `admin` & `manager` only)
- `Company_Rules.pdf` (Company-wide)
- `Annual_Report.pdf` (Company-wide)
- `Project_Report.docx` (Company-wide)

## Demo Questions
1. **Grounded RAG with Citation**:
   - *"How many paid leaves can an employee take in a year?"*
   - Expected: **24 paid leaves** with citation `[HR_Policy.pdf, 2]`.
2. **Permission Enforcement Test**:
   - Log in as `employee@company.com` and ask: *"What is the executive salary total in Salary_Report.xlsx?"*
   - Expected: No restricted salary content and no citations to `Salary_Report.xlsx`.
3. **Multi-Agent Research & Sandbox Calculation**:
   - Open `/research`, select `Annual_Report.pdf`, and ask: *"Analyze the annual report and summarize revenue growth"*
   - Expected: Computed `25.0%` YoY growth (2023 -> 2024) with Python calculation code and downloadable DOCX/PDF report.
