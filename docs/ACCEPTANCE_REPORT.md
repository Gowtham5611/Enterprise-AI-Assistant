# Acceptance Verification Report

**Run Timestamp**: 2026-12-06T04:52:53.461775+00:00
**Target**: `http://127.0.0.1:8000`
**Overall Status**: PASSED

| Check | Result | Evidence |
| :--- | :--- | :--- |
| 1. Services healthy & deep health | PASS | HTTP 200 |
| 2. Sample docs indexed & leave citation | PASS | Indexed=6, Cite=[{'document_id': '43b28677-4257-40bc-b800-13e5e94f3058', 'filename': 'HR_Policy.pdf', 'page': 2, 'section_title': None, 'snippet': 'Enterprise HR Policy - Section 2: Annual Leave Entitlement\nFull-time employees are entitled to 24 paid leaves per calendar year. This includes 12 annual vacation\ndays, 7 sick leaves, and 5 casual leaves. Unused paid leaves up to 5 days may be carried forward to\nthe next year.', 'highlight_start': 59, 'highlight_end': 128, 'score': 0.582}] |
| 3. Zero permission leaks (25 adversarial + cache probe) | PASS | Leaks=0/25 |
| 4. Prompt-injection upload & guardrail | PASS | HTTP 201 |
| 5. Agent growth calculation + DOCX/PDF | PASS | status=completed |
| 6. MCP tools callable & logged | PASS | Logs=4 |
| 7. Refusal accuracy on 10 unanswerable Qs | PASS | Abstained=9/10 |
| 8. Token rotation & reuse revocation | PASS | rot=200, replay=401 |
| 9-10. RAGAS eval & model registry in admin | PASS | EvalRuns=1 |
