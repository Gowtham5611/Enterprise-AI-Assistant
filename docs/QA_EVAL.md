# FedSecureAI QA Evaluation Report

- **Date**: 2026-12-06 06:20 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **Indexed PDFs**: 3 (FINAL_RESEARCH_PAPER_IEEE.pdf, Final_Research_Paper_Taylor.pdf, FINAL_REPORT.pdf)
- **Total Chunks Indexed**: 102
- **LLM Status**: `llama3.2:3b` (unavailable: LLM not available: start Ollama or set GEMINI_API_KEY ())
- **Recall@5 (answerable)**: 28/29 (96.55%)
- **Pass Rate**: 29/31 (93.55%)
- **Placeholder Answers**: 1
- **Raw-Chunk Answers**: 0

| ID | Question | Query Type | Top-1 Source | Status |
| --- | --- | --- | --- | --- |
| 1 | Who is the guide for the FedSecureAI project? | factoid_metadata | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | PASS |
| 2 | Who are the authors of the FedSecureAI IEEE research pa | factoid_metadata | Final_Research_Paper_Taylor.pdf p.1 | PASS |
| 3 | What are the USNs of Gowtham R and Eshan Gowda D K? | factoid_metadata | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | PASS |
| 4 | Which institution and department developed FedSecureAI? | factoid_metadata | Final_Research_Paper_Taylor.pdf p.1 | PASS |
| 5 | What models and federated learning algorithms are used  | numeric_metric | FINAL_REPORT.pdf p.33 | PASS |
| 6 | What dataset is used in the FedSecureAI benchmark? | list_summary | FINAL_REPORT.pdf p.12 | PASS |
| 7 | What is the operating decision threshold theta* used on | numeric_metric | Final_Research_Paper_Taylor.pdf p.14 | PASS |
| 8 | What are the precision and F1-score at threshold 0.3378 | list_summary | FINAL_RESEARCH_PAPER_IEEE.pdf p.7 | PASS |
| 9 | How many configurations are evaluated in the FedSecureA | numeric_metric | FINAL_REPORT.pdf p.12 | PASS |
| 10 | What are the limitations and future work extensions men | list_summary | FINAL_REPORT.pdf p.48 | PASS |
| 11 | What is FedSecureAI's 2026 annual revenue in USD? | numeric_metric | Final_Research_Paper_Taylor.pdf p.1 | FAIL |
| 12 | How many ground-truth laundering events are in the IBM  | numeric_metric | Final_Research_Paper_Taylor.pdf p.3 | PASS |
| 13 | What chronological split ratio is used in FedSecureAI? | list_summary | FINAL_REPORT.pdf p.20 | PASS |
| 14 | How many federated clients and global rounds are used i | numeric_metric | FINAL_REPORT.pdf p.33 | PASS |
| 15 | What is the PR-AUC and ROC-AUC of centralized_lstm on t | numeric_metric | FINAL_REPORT.pdf p.38 | FAIL |
| 16 | What is the PR-AUC and ROC-AUC of centralized_gru on th | numeric_metric | FINAL_REPORT.pdf p.38 | PASS |
| 17 | What is the input sequence length L and feature dimensi | list_summary | FINAL_RESEARCH_PAPER_IEEE.pdf p.9 | PASS |
| 18 | How many recurrent layers, hidden units per direction,  | numeric_metric | FINAL_RESEARCH_PAPER_IEEE.pdf p.9 | PASS |
| 19 | What sequence padding strategy is used in FedSecureAI? | numeric_metric | FINAL_REPORT.pdf p.12 | PASS |
| 20 | Why are accuracy and ROC-AUC insufficient alone for AML | numeric_metric | FINAL_RESEARCH_PAPER_IEEE.pdf p.2 | PASS |
| 21 | Who are the five co-authors listed on the Taylor & Fran | factoid_metadata | Final_Research_Paper_Taylor.pdf p.1 | PASS |
| 22 | What is the email address of Faculty Guide Vinutha H? | factoid_metadata | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | PASS |
| 23 | What is the positive prevalence in the training/validat | comparison | FINAL_RESEARCH_PAPER_IEEE.pdf p.4 | PASS |
| 24 | How many true positives, false positives, and true nega | numeric_metric | Final_Research_Paper_Taylor.pdf p.14 | PASS |
| 25 | How many under-review transactions scored just below cu | numeric_metric | Final_Research_Paper_Taylor.pdf p.20 | PASS |
| 26 | What is the champion configuration c_3 in Appendix A an | numeric_metric | FINAL_REPORT.pdf p.38 | PASS |
| 27 | What validation threshold tau is reported for alpha = 0 | numeric_metric | Final_Research_Paper_Taylor.pdf p.11 | PASS |
| 28 | What validation threshold tau is reported for alpha = 0 | numeric_metric | Final_Research_Paper_Taylor.pdf p.11 | PASS |
| 29 | What are the responsibilities of Eshan Gowda D K in Tab | list_summary | FINAL_REPORT.pdf p.46 | PASS |
| 30 | What does Figure 9 show regarding normal versus risky t | comparison | FINAL_RESEARCH_PAPER_IEEE.pdf p.8 | PASS |
| 31 | What is the stock ticker and Q4 2025 net profit of FedS | list_summary | FINAL_RESEARCH_PAPER_IEEE.pdf p.1 | PASS |
