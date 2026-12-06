# FedSecureAI 40-Question QA Evaluation Report

- **Date**: 2026-12-06 13:02 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **LLM**: `gemini-3.5-flash-lite` (active)
- **Total Chunks Indexed**: 96
- **Overall Pass Rate**: 36/40 (90.00%)
- **Dev Split Pass Rate**: 20/20 (100.00%)
- **Held-Out Split Pass Rate**: 16/20 (80.00%)
- **Retrieval Recall@5**: 29/30 (96.67%)
- **Placeholder Answers**: 0 | **Raw-Chunk Answers**: 0

## Per-Category Pass Rates
| Category | Passed | Total | Rate |
| --- | --- | --- | --- |
| factoid_metadata | 5 | 6 | 83.33% |
| list_summary | 2 | 2 | 100.00% |
| numeric_metric | 10 | 12 | 83.33% |
| relational | 5 | 5 | 100.00% |
| sql_data | 4 | 5 | 80.00% |
| table_figure | 5 | 5 | 100.00% |
| unanswerable | 5 | 5 | 100.00% |

## Per-Question Results
| ID | Split | Category | Question | Source | Latency | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | dev | factoid_metadata | Who is the guide for the FedSecureAI project? | FINAL_REPORT.pdf p.48 | 15119ms | PASS |
| 2 | dev | factoid_metadata | Who are the authors of the FedSecureAI IEEE rese | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | 12566ms | PASS |
| 3 | held_out | factoid_metadata | What are the USNs of Gowtham R and Eshan Gowda D | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | 14046ms | PASS |
| 4 | dev | factoid_metadata | Which institution and department developed FedSe | Final_Research_Paper_Taylor.pdf p.1 | 14849ms | PASS |
| 5 | dev | list_summary | What models and federated learning algorithms ar | FINAL_REPORT.pdf p.33 | 20558ms | PASS |
| 6 | dev | factoid_metadata | What dataset and total transaction count are use | FINAL_REPORT.pdf p.12 | 25828ms | PASS |
| 7 | dev | numeric_metric | What is the PR-AUC, ROC-AUC, F1, precision, and  | FINAL_REPORT.pdf p.44 | 26977ms | PASS |
| 8 | held_out | numeric_metric | What is the chronological split ratio used in Fe | FINAL_REPORT.pdf p.20 | 23246ms | FAIL |
| 9 | held_out | numeric_metric | How many configurations are evaluated in the mas | FINAL_RESEARCH_PAPER_IEEE.pdf p.5 | 19325ms | PASS |
| 10 | held_out | list_summary | What are the limitations and future work extensi | FINAL_REPORT.pdf p.48 | 20289ms | PASS |
| 11 | dev | numeric_metric | How does FedAvg compare to FedProx in mean PR-AU | FINAL_REPORT.pdf p.41 | 19000ms | PASS |
| 12 | held_out | numeric_metric | How many ground-truth laundering events are in t | Final_Research_Paper_Taylor.pdf p.3 | 21901ms | PASS |
| 13 | dev | numeric_metric | How many federated clients and global rounds are | FINAL_REPORT.pdf p.33 | 20962ms | PASS |
| 14 | held_out | numeric_metric | What is the operating decision threshold theta*  | Final_Research_Paper_Taylor.pdf p.14 | 19089ms | PASS |
| 15 | held_out | numeric_metric | What are the precision and F1-score at threshold | FINAL_RESEARCH_PAPER_IEEE.pdf p.7 | 19130ms | PASS |
| 16 | dev | numeric_metric | What is the PR-AUC and ROC-AUC of centralized_gr | FINAL_REPORT.pdf p.38 | 19618ms | PASS |
| 17 | held_out | numeric_metric | Why are accuracy and ROC-AUC insufficient alone  | FINAL_REPORT.pdf p.44 | 16791ms | FAIL |
| 18 | held_out | factoid_metadata | Who are the five co-authors listed on the Taylor | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | 18775ms | FAIL |
| 19 | held_out | numeric_metric | What is the positive prevalence in the training/ | Final_Research_Paper_Taylor.pdf p.5 | 19168ms | PASS |
| 20 | dev | numeric_metric | How many true positives, false positives, and tr | Final_Research_Paper_Taylor.pdf p.14 | 19968ms | PASS |
| 21 | dev | table_figure | What is the input sequence length L, feature dim | FINAL_RESEARCH_PAPER_IEEE.pdf p.9 | 18202ms | PASS |
| 22 | held_out | table_figure | What is the champion configuration c_3 in Append | FINAL_REPORT.pdf p.38 | 17660ms | PASS |
| 23 | dev | table_figure | What validation threshold tau is reported for al | Final_Research_Paper_Taylor.pdf p.11 | 19721ms | PASS |
| 24 | held_out | table_figure | What is the PR-AUC and ROC-AUC of centralized_ls | FINAL_RESEARCH_PAPER_IEEE.pdf p.6 | 18100ms | PASS |
| 25 | held_out | table_figure | What does Figure 9 show regarding normal versus  | FINAL_RESEARCH_PAPER_IEEE.pdf p.8 | 15461ms | PASS |
| 26 | dev | relational | Compare the operating thresholds 0.3378 and 0.35 | Final_Research_Paper_Taylor.pdf p.10 | 17200ms | PASS |
| 27 | held_out | relational | Compare FedAvg and FedProx across all FedSecureA | FINAL_REPORT.pdf p.16 | 19523ms | PASS |
| 28 | dev | relational | Who authored and guided the FedSecureAI project  | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | 20124ms | PASS |
| 29 | held_out | relational | Compare LSTM versus GRU performance across the F | Final_Research_Paper_Taylor.pdf p.1 | 19246ms | PASS |
| 30 | dev | relational | What are Eshan Gowda D K's responsibilities in T | FINAL_REPORT.pdf p.46 | 20157ms | PASS |
| 31 | dev | unanswerable | What is FedSecureAI's 2026 annual revenue in USD | FINAL_REPORT.pdf p.50 | 20160ms | PASS |
| 32 | dev | unanswerable | What is the capital of France? | FINAL_RESEARCH_PAPER_IEEE.pdf p.10 | 21232ms | PASS |
| 33 | held_out | unanswerable | What is the stock ticker and Q4 2025 net profit  | FINAL_REPORT.pdf p.41 | 19451ms | PASS |
| 34 | held_out | unanswerable | What is the CEO's annual bonus in the FedSecureA | FINAL_REPORT.pdf p.49 | 19465ms | PASS |
| 35 | held_out | unanswerable | What is the street address of BMS College of Eng | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | 17643ms | PASS |
| 36 | dev | sql_data | What is the average salary by department in empl | employees_leaves.csv (SQL) | 5796ms | PASS |
| 37 | dev | sql_data | How many employees are in the HR department in e | employees_leaves.csv (SQL) | 5654ms | PASS |
| 38 | held_out | sql_data | What is the total paid leaves across all employe | employees_leaves.csv (SQL) | 5550ms | PASS |
| 39 | held_out | sql_data | Which employee has the highest salary in employe | employees_leaves.csv (SQL) | 5461ms | FAIL |
| 40 | dev | sql_data | What is the average paid leave balance by depart | employees_leaves.csv (SQL) | 5597ms | PASS |
