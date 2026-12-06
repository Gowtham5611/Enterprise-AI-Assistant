# FedSecureAI 60-Question QA Evaluation Report (v2)

- **Date**: 2026-12-06 17:15 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **LLM**: `gemini-3.5-flash-lite` (active)
- **Total Chunks Indexed**: 182
- **Overall Pass Rate**: 57/60 (95.00%)
- **Dev Split Pass Rate**: 30/31 (96.77%)
- **Held-Out Split Pass Rate**: 27/29 (93.10%)
- **Retrieval Recall@5**: 45/45 (100.00%)
- **Placeholder Answers**: 0 | **Raw-Chunk Answers**: 0

## Per-Mode Latency & Length
| Mode | Queries | Median First-Token | Median Total | Median Words |
| --- | ---: | ---: | ---: | ---: |
| `concise` | 50 | 21259 ms | 21487 ms | 20 |
| `detailed` | 10 | 24681 ms | 26423 ms | 219 |

## Per-Category Pass Rates
| Category | Passed | Total | Rate |
| --- | --- | --- | --- |
| factoid_metadata | 10 | 11 | 90.91% |
| list_summary | 2 | 2 | 100.00% |
| numeric_metric | 11 | 12 | 91.67% |
| relational | 4 | 4 | 100.00% |
| sql_data | 4 | 5 | 80.00% |
| table_figure | 16 | 16 | 100.00% |
| unanswerable | 10 | 10 | 100.00% |

## Per-Question Results
| ID | Split | Category | Question | Source | Latency | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | dev | factoid_metadata | What is the USN of Eshan Gowda D K? | FINAL_REPORT.pdf p.4 | 37441ms | PASS |
| 2 | dev | factoid_metadata | Give the USN of eshan gowA. | FINAL_REPORT.pdf p.2 | 29249ms | PASS |
| 3 | held_out | factoid_metadata | What is the USN of Gowtham R? | FINAL_REPORT.pdf p.3 | 15823ms | PASS |
| 4 | held_out | factoid_metadata | What is the USN of Nithin E T? | FINAL_REPORT.pdf p.4 | 17510ms | PASS |
| 5 | dev | factoid_metadata | What is the USN of Mohammed Aqueel? | FINAL_REPORT.pdf p.4 | 29384ms | PASS |
| 6 | dev | factoid_metadata | Who is the faculty guide for the FedSecureAI pro | FINAL_REPORT.pdf p.48 | 16219ms | PASS |
| 7 | held_out | factoid_metadata | What is the course code, semester, and section o | FINAL_REPORT.pdf p.2 | 30163ms | FAIL |
| 8 | dev | factoid_metadata | Which college and university are listed on the F | FINAL_REPORT.pdf p.2 | 16816ms | PASS |
| 9 | held_out | factoid_metadata | What dataset and total transaction count are rep | FINAL_REPORT.pdf p.12 | 11220ms | PASS |
| 10 | dev | factoid_metadata | What fixed random seed and data versioning tool  | FINAL_REPORT.pdf p.35 | 10662ms | PASS |
| 11 | dev | list_summary | List the deep learning sequence models and feder | FINAL_REPORT.pdf p.18 | 14098ms | PASS |
| 12 | held_out | list_summary | Summarize the tools and technologies listed in T | FINAL_REPORT.pdf p.32 | 26246ms | PASS |
| 13 | dev | numeric_metric | What are the PR-AUC, ROC-AUC, F1-score, precisio | FINAL_REPORT.pdf p.44 | 16228ms | PASS |
| 14 | held_out | numeric_metric | How many alerts per 10,000 transactions does the | FINAL_REPORT.pdf p.44 | 12567ms | PASS |
| 15 | dev | numeric_metric | What is the chronological split ratio and train/ | FINAL_REPORT.pdf p.12 | 10278ms | PASS |
| 16 | held_out | numeric_metric | How many columns are in the IBM AML HI-Small dat | FINAL_REPORT.pdf p.12 | 9008ms | PASS |
| 17 | dev | numeric_metric | How many federated clients and global rounds are | FINAL_REPORT.pdf p.33 | 9685ms | PASS |
| 18 | held_out | numeric_metric | What percentage of client data does Client 3 hol | FINAL_REPORT.pdf p.33 | 13350ms | PASS |
| 19 | dev | numeric_metric | What is the proximal coefficient mu used for Fed | FINAL_REPORT.pdf p.41 | 14661ms | PASS |
| 20 | held_out | numeric_metric | What is the PR-AUC, precision, and recall of the | FINAL_REPORT.pdf p.44 | 20535ms | PASS |
| 21 | dev | table_figure | In Table 7.5, what are the mean PR-AUC values fo | FINAL_REPORT.pdf p.41 | 21927ms | PASS |
| 22 | held_out | table_figure | In Table 7.5, what are the mean PR-AUC values fo | FINAL_REPORT.pdf p.41 | 21361ms | PASS |
| 23 | dev | table_figure | What is the mean centralized baseline PR-AUC in  | FINAL_REPORT.pdf p.41 | 21612ms | PASS |
| 24 | held_out | table_figure | In Table 7.6, what are the PR-AUC, ROC-AUC, thre | FINAL_REPORT.pdf p.42 | 23978ms | PASS |
| 25 | dev | table_figure | In Table 7.6, what validation threshold is repor | FINAL_REPORT.pdf p.42 | 20721ms | PASS |
| 26 | held_out | table_figure | In Table A.1, what is the PR-AUC, ROC-AUC, and p | FINAL_REPORT.pdf p.54 | 20714ms | PASS |
| 27 | dev | table_figure | In Table A.1, what is the PR-AUC and ROC-AUC of  | FINAL_REPORT.pdf p.54 | 24582ms | PASS |
| 28 | held_out | table_figure | In Table A.1, what is the PR-AUC, ROC-AUC, and F | FINAL_REPORT.pdf p.54 | 22595ms | PASS |
| 29 | dev | table_figure | What are Gowtham R's responsibilities in Table 8 | FINAL_REPORT.pdf p.45 | 23338ms | PASS |
| 30 | held_out | table_figure | What are Nithin E T's responsibilities in Table  | FINAL_REPORT.pdf p.45 | 24606ms | PASS |
| 31 | dev | table_figure | What are Mohammed Aqueel's responsibilities in T | FINAL_REPORT.pdf p.45 | 24108ms | PASS |
| 32 | held_out | table_figure | What are Eshan Gowda D K's responsibilities in T | FINAL_REPORT.pdf p.46 | 20890ms | PASS |
| 33 | dev | table_figure | What does Figure 7.1 show about PR-AUC and ROC-A | FINAL_REPORT.pdf p.38 | 27712ms | PASS |
| 34 | held_out | table_figure | What does Figure 7.2 show on the held-out test s | FINAL_REPORT.pdf p.40 | 27960ms | PASS |
| 35 | dev | relational | Compare the mean PR-AUC by architecture (LSTM, B | FINAL_REPORT.pdf p.41 | 26007ms | PASS |
| 36 | held_out | relational | Compare FedAvg and FedProx in Table 7.5 and expl | FINAL_REPORT.pdf p.41 | 25668ms | PASS |
| 37 | dev | relational | Compare the centralized_gru baseline PR-AUC agai | FINAL_REPORT.pdf p.42 | 27141ms | PASS |
| 38 | held_out | relational | Why does the hybrid ensemble select alpha = 1.00 | FINAL_REPORT.pdf p.47 | 28718ms | PASS |
| 39 | dev | numeric_metric | In Table A.1, what is the PR-AUC and F1-score of | FINAL_REPORT.pdf p.12 | 24558ms | FAIL |
| 40 | held_out | numeric_metric | In Table A.1, what is the PR-AUC and ROC-AUC of  | FINAL_REPORT.pdf p.54 | 23321ms | PASS |
| 41 | dev | numeric_metric | In Table A.1, what is the PR-AUC of c_5 (IID, Fe | FINAL_REPORT.pdf p.54 | 24789ms | PASS |
| 42 | held_out | numeric_metric | In Table A.1, what is the PR-AUC of c_2 (IID, Fe | FINAL_REPORT.pdf p.54 | 16372ms | PASS |
| 43 | dev | unanswerable | What is FedSecureAI's 2026 annual revenue in USD | FINAL_REPORT.pdf p.21 | 16823ms | PASS |
| 44 | dev | unanswerable | What is the capital of France? | FINAL_REPORT.pdf p.1 | 23130ms | PASS |
| 45 | dev | unanswerable | What is the stock ticker of FedSecureAI Corp? | FINAL_REPORT.pdf p.14 | 23965ms | PASS |
| 46 | dev | unanswerable | What is the CEO's annual bonus in FedSecureAI? | FINAL_REPORT.pdf p.49 | 24311ms | PASS |
| 47 | dev | unanswerable | What is the London campus address of BMS College | FINAL_REPORT.pdf p.2 | 24570ms | PASS |
| 48 | held_out | unanswerable | What is the GDP of India in 2025 according to Fe | FINAL_REPORT.pdf p.21 | 22371ms | PASS |
| 49 | held_out | unanswerable | Who won the 2022 FIFA World Cup? | FINAL_REPORT.pdf p.26 | 24200ms | PASS |
| 50 | held_out | unanswerable | What is the quarterly profit margin of FedSecure | FINAL_REPORT.pdf p.11 | 25137ms | PASS |
| 51 | held_out | unanswerable | What is Dr. Vinutha H's personal home phone numb | FINAL_REPORT.pdf p.4 | 25155ms | PASS |
| 52 | held_out | unanswerable | Which AWS region hosts FedSecureAI's production  | FINAL_REPORT.pdf p.12 | 22818ms | PASS |
| 53 | dev | sql_data | What is the average salary by department in empl | employees_leaves.csv (SQL) | 2150ms | PASS |
| 54 | dev | sql_data | How many employees are in the HR department in e | employees_leaves.csv (SQL) | 2112ms | PASS |
| 55 | held_out | sql_data | What is the total paid leaves across all employe | employees_leaves.csv (SQL) | 1538ms | PASS |
| 56 | held_out | sql_data | Which employee has the highest salary in employe | employees_leaves.csv (SQL) | 3420ms | FAIL |
| 57 | dev | sql_data | What is the average paid leave balance by depart | employees_leaves.csv (SQL) | 1357ms | PASS |
| 58 | held_out | factoid_metadata | What is the title of the FedSecureAI Final Repor | FINAL_REPORT.pdf p.3 | 26600ms | PASS |
| 59 | dev | table_figure | In Table 7.6, what is the Brier score and F1 for | FINAL_REPORT.pdf p.42 | 26402ms | PASS |
| 60 | held_out | table_figure | In Table A.1, compare c_7 (Non-IID, FedAvg, GRU) | FINAL_REPORT.pdf p.54 | 24713ms | PASS |
