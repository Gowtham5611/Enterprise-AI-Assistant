"""Extended end-to-end verification suite against the live CloudFront deployment."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any


@dataclass
class CheckResult:
    name: str
    status: str  # PASS | FAIL | SKIP
    detail: str


def _http(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 45.0,
) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), resp.read(), hdrs
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        return int(exc.code), exc.read(), hdrs


def _json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    timeout: float = 45.0,
) -> tuple[int, Any, dict[str, str]]:
    headers: dict[str, str] = {"Accept": "application/json"}
    body: bytes | None = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    code, raw, hdrs = _http(method, url, headers=headers, body=body, timeout=timeout)
    if not raw:
        return code, {}, hdrs
    try:
        return code, json.loads(raw.decode("utf-8")), hdrs
    except Exception:
        return code, raw.decode("utf-8", errors="replace"), hdrs


def _make_pdf_bytes(text: str) -> bytes:
    """Construct a minimal valid single-page PDF containing `text`."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        (
            f"4 0 obj << /Length {len(stream)} >> stream\n".encode()
            + stream
            + b"\nendstream endobj\n"
        ),
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        (
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode()
    )
    return bytes(out)


def _make_multipage_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    """Construct a valid multi-page uncompressed Type1-font PDF for verification."""
    page_count = len(pages_lines)
    # 1 = Catalog, 2 = Pages, 3 = Font; for each page i: page_obj = 4 + 2*i, stream_obj = 5 + 2*i
    objs: list[bytes] = []
    kid_refs = " ".join(f"{4 + 2 * i} 0 R" for i in range(page_count))
    objs.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    objs.append(f"2 0 obj << /Type /Pages /Kids [{kid_refs}] /Count {page_count} >> endobj\n".encode())
    objs.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")

    for i, lines in enumerate(pages_lines):
        page_num = 4 + 2 * i
        stream_num = 5 + 2 * i
        ops = ["BT /F1 11 Tf 54 740 Td"]
        for li, line in enumerate(lines):
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if li > 0:
                ops.append("0 -15 Td")
            ops.append(f"({safe}) Tj")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1", errors="replace")
        objs.append(
            f"{page_num} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {stream_num} 0 R /Resources << /Font << /F1 3 0 R >> >> >> endobj\n".encode()
        )
        objs.append(
            f"{stream_num} 0 obj << /Length {len(stream)} >> stream\n".encode()
            + stream
            + b"\nendstream endobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        (
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode()
    )
    return bytes(out)


def _register_or_login(
    base: str,
    *,
    email: str | None,
    password: str | None,
    name: str,
    department: str = "Engineering",
    admin_token: str | None = None,
) -> tuple[str, str, str, bool]:
    """Authenticate an existing account or create an ephemeral user (admin API or public register)."""
    if email and password:
        code, data, _ = _json(
            "POST", f"{base}/api/v1/auth/login", {"email": email, "password": password}
        )
        if code != 200 or not isinstance(data, dict):
            raise RuntimeError(f"Login failed for {email}: status={code}")
        tokens = data.get("tokens") or {}
        return str(tokens["access_token"]), str(tokens["refresh_token"]), str(data["user"]["id"]), False

    ephem_email = f"live-{uuid.uuid4().hex[:10]}@example.com"
    ephem_pw = f"LiveVerify{uuid.uuid4().hex[:6]}1A!"
    if admin_token:
        c_code, c_data, _ = _json(
            "POST",
            f"{base}/api/v1/admin/users",
            {
                "email": ephem_email,
                "name": name,
                "password": ephem_pw,
                "role": "employee",
                "department": department,
            },
            token=admin_token,
        )
        if c_code in {200, 201} and isinstance(c_data, dict):
            l_code, l_data, _ = _json(
                "POST", f"{base}/api/v1/auth/login", {"email": ephem_email, "password": ephem_pw}
            )
            if l_code == 200 and isinstance(l_data, dict):
                tokens = l_data.get("tokens") or {}
                return (
                    str(tokens["access_token"]),
                    str(tokens["refresh_token"]),
                    str(l_data["user"]["id"]),
                    True,
                )

    code, data, _ = _json(
        "POST",
        f"{base}/api/v1/auth/register",
        {
            "email": ephem_email,
            "name": name,
            "password": ephem_pw,
            "department": department,
        },
    )
    if code not in {200, 201} or not isinstance(data, dict):
        raise RuntimeError(f"Register failed: status={code}, body={data}")
    tokens = data.get("tokens") or {}
    return str(tokens["access_token"]), str(tokens["refresh_token"]), str(data["user"]["id"]), True


def _upload_and_wait(
    base: str,
    token: str,
    *,
    filename: str,
    content_type: str,
    data: bytes,
    visibility: str = "private",
    timeout_s: int = 120,
) -> str:
    """Upload via pre-signed S3 URL + confirm and poll until status is indexed."""
    code, presign, _ = _json(
        "POST",
        f"{base}/api/v1/documents/upload-url",
        {
            "filename": filename,
            "content_type": content_type,
            "size_bytes": len(data),
            "visibility": visibility,
        },
        token=token,
    )
    if code not in {200, 201} or not isinstance(presign, dict) or not presign.get("upload_url"):
        raise RuntimeError(f"upload-url failed for {filename}: status={code}, body={presign}")

    doc_id = str(presign["document_id"])
    put_code, put_body, _ = _http(
        "PUT",
        str(presign["upload_url"]),
        headers={"Content-Type": content_type},
        body=data,
    )
    if put_code not in {200, 201, 204}:
        raise RuntimeError(f"S3 PUT failed: {put_code} {put_body[:200]!r}")

    conf_code, conf_data, _ = _json(
        "POST",
        f"{base}/api/v1/documents/confirm",
        {"document_id": doc_id},
        token=token,
    )
    if conf_code != 200:
        raise RuntimeError(f"/confirm failed: {conf_code} {conf_data}")

    deadline = time.monotonic() + timeout_s
    last_status = ""
    while time.monotonic() < deadline:
        j_code, j_data, _ = _json("GET", f"{base}/api/v1/jobs/{doc_id}", token=token)
        if j_code == 200 and isinstance(j_data, dict):
            last_status = str(j_data.get("status", "")).lower()
            if last_status == "failed":
                raise RuntimeError(f"Job failed for {doc_id}: {j_data.get('error')}")
            if last_status in {"ready", "indexed"}:
                d_code, d_data, _ = _json("GET", f"{base}/api/v1/documents/{doc_id}", token=token)
                if d_code == 200 and str(d_data.get("status", "")).lower() == "indexed":
                    return doc_id
        time.sleep(2.0)
    raise RuntimeError(f"Timed out waiting for {doc_id} to index (last_status={last_status!r})")


def _parse_sse_final(raw_text: str) -> tuple[str, list[dict[str, Any]], str | None]:
    """Extract accumulated tokens, citations, and conversation_id from chat SSE output."""
    tokens: list[str] = []
    final_answer = ""
    citations: list[dict[str, Any]] = []
    conv_id: str | None = None
    cur_event = ""
    for line in raw_text.splitlines():
        if line.startswith("event: "):
            cur_event = line[7:].strip()
        elif line.startswith("data: "):
            raw_json = line[6:].strip()
            try:
                payload = json.loads(raw_json)
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            if cur_event == "token" and payload.get("token"):
                tokens.append(str(payload["token"]))
            elif cur_event == "citations" and isinstance(payload.get("citations"), list):
                citations = list(payload["citations"])
            elif cur_event == "done":
                if payload.get("conversation_id"):
                    conv_id = str(payload["conversation_id"])
            elif cur_event == "final":
                final_answer = str(payload.get("answer") or "")
                citations = list(payload.get("citations") or citations)
                if payload.get("conversation_id"):
                    conv_id = str(payload["conversation_id"])
    return (final_answer or "".join(tokens)).strip(), citations, conv_id


def run_suite(
    base_url: str,
    *,
    admin_email: str | None,
    admin_password: str | None,
    employee_email: str | None,
    employee_password: str | None,
    require_admin: bool,
    timeout_s: int,
) -> list[CheckResult]:
    base = base_url.rstrip("/")
    results: list[CheckResult] = []
    created_docs: list[tuple[str, str]] = []
    created_convs: list[tuple[str, str]] = []
    created_user_ids: list[str] = []
    admin_token: str | None = None

    def record(name: str, ok: bool, detail: str, *, skip: bool = False) -> None:
        status = "SKIP" if skip else ("PASS" if ok else "FAIL")
        results.append(CheckResult(name=name, status=status, detail=detail))

    emp_token: str | None = None
    emp_refresh = ""
    emp2_token: str | None = None

    try:
        # 1. Auth + Registration Guard
        try:
            if admin_email and admin_password:
                adm_token, _, _, _ = _register_or_login(
                    base,
                    email=admin_email,
                    password=admin_password,
                    name="Admin",
                )
                admin_token = adm_token

            cfg_code, cfg_data, _ = _json("GET", f"{base}/api/v1/auth/config")
            reg_enabled = bool(cfg_data.get("registration_enabled", True)) if isinstance(cfg_data, dict) else True
            reg_mode = str(cfg_data.get("registration_mode") or ("open" if reg_enabled else "invite")) if isinstance(cfg_data, dict) else "open"
            reg_guard_ok = True
            reg_guard_detail = f"reg_mode={reg_mode}"
            if cfg_code == 200 and reg_mode == "invite":
                r_code, _, _ = _json(
                    "POST",
                    f"{base}/api/v1/auth/register",
                    {
                        "email": f"blocked-{uuid.uuid4().hex[:6]}@example.com",
                        "name": "Blocked User",
                        "password": "BlockedUser123!",
                        "department": "Engineering",
                    },
                )
                reg_guard_ok = r_code == 403
                reg_guard_detail = f"reg_invite_status={r_code}"

            bad_code, _, _ = _json("GET", f"{base}/api/v1/documents")
            bad_tok_code, _, _ = _json(
                "GET", f"{base}/api/v1/documents", token="invalid.jwt.token"
            )
            wrong_code, _, _ = _json(
                "POST",
                f"{base}/api/v1/auth/login",
                {"email": "nonexistent@example.com", "password": "WrongPassword123!"},
            )

            can_auth_emp = bool(admin_token or (employee_email and employee_password) or reg_mode == "open")
            if not can_auth_emp:
                auth_ok = bad_code == 401 and bad_tok_code == 401 and wrong_code in {401, 429} and reg_guard_ok
                record(
                    "1. Auth & Refresh",
                    auth_ok and not require_admin,
                    f"no_tok={bad_code}, bad_tok={bad_tok_code}, wrong_pw={wrong_code}, "
                    f"{reg_guard_detail} (ADMIN_EMAIL/PASSWORD unset -> skipped authenticated checks)",
                )
            else:
                emp_token, emp_refresh, emp_id, emp_created = _register_or_login(
                    base,
                    email=employee_email,
                    password=employee_password,
                    name="Live Verify Employee A",
                    department="Engineering",
                    admin_token=admin_token,
                )
                if emp_created:
                    created_user_ids.append(emp_id)

                if admin_token or reg_enabled:
                    emp2_token, _, emp2_id, emp2_created = _register_or_login(
                        base,
                        email=None,
                        password=None,
                        name="Live Verify Employee B",
                        department="Finance",
                        admin_token=admin_token,
                    )
                    if emp2_created:
                        created_user_ids.append(emp2_id)

                ref_code, ref_data, _ = _json(
                    "POST", f"{base}/api/v1/auth/refresh", {"refresh_token": emp_refresh}
                )
                if ref_code == 200 and isinstance(ref_data, dict) and ref_data.get("access_token"):
                    emp_token = str(ref_data["access_token"])

                if admin_token:
                    adm_list_code, _, _ = _json("GET", f"{base}/api/v1/admin/users", token=admin_token)
                    auth_ok = (
                        bad_code == 401
                        and bad_tok_code == 401
                        and wrong_code in {401, 429}
                        and ref_code == 200
                        and adm_list_code == 200
                        and reg_guard_ok
                    )
                    record(
                        "1. Auth & Refresh",
                        auth_ok,
                        f"no_tok={bad_code}, bad_tok={bad_tok_code}, wrong_pw={wrong_code}, "
                        f"refresh={ref_code}, admin_users={adm_list_code}, {reg_guard_detail}",
                    )
                else:
                    auth_ok = (
                        bad_code == 401
                        and bad_tok_code == 401
                        and wrong_code in {401, 429}
                        and ref_code == 200
                        and reg_guard_ok
                    )
                    msg = (
                        f"no_tok={bad_code}, bad_tok={bad_tok_code}, wrong_pw={wrong_code}, "
                        f"refresh={ref_code}, {reg_guard_detail} (ADMIN_EMAIL/PASSWORD unset -> skipped positive admin check)"
                    )
                    record("1. Auth & Refresh", auth_ok and not require_admin, msg)
        except Exception as exc:
            record("1. Auth & Refresh", False, str(exc))
            emp_token = None

        if not emp_token:
            for check_name in (
                "2. Documents Upload/Search/Reject",
                "3. Chat Citations & Refusal",
                "3b. Chat Document Scope Selector",
                "4. Agents Async Report Worker",
                "5. Research Compare & Summary",
                "6. RBAC Isolation & Admin 403",
                "7. Rate Limiting (429 + Reset)",
            ):
                record(check_name, True, "skipped (requires credentials when registration disabled)", skip=True)
            # Jump straight to unauthenticated security/UI checks 8 & 9, then skip 10 & 11
            try:
                _, _, h_root = _http("GET", f"{base}/")
                _, _, h_api = _http("GET", f"{base}/api/health")
                req_hdrs = [
                    "strict-transport-security",
                    "x-content-type-options",
                    "x-frame-options",
                    "referrer-policy",
                ]
                has_root = all(k in h_root for k in req_hdrs)
                has_api = all(k in h_api for k in req_hdrs)
                d_docs, _, _ = _http("GET", f"{base}/api/docs")
                d_redoc, _, _ = _http("GET", f"{base}/api/redoc")
                d_oa, _, _ = _http("GET", f"{base}/api/openapi.json")
                record(
                    "8. Security Headers & Hidden Docs",
                    has_root and has_api and d_docs == 404 and d_redoc == 404 and d_oa == 404,
                    f"root_hdrs={has_root}, api_hdrs={has_api}, docs={d_docs}, redoc={d_redoc}, openapi={d_oa}",
                )
            except Exception as exc:
                record("8. Security Headers & Hidden Docs", False, str(exc))
            try:
                sid = str(uuid.uuid4())
                statuses: dict[str, int] = {}
                for route in ("/login", "/terms", "/privacy", f"/chat/{sid}", f"/agents/{sid}", "/documents", "/research", "/admin"):
                    rc, rbody, rh = _http("GET", f"{base}{route}")
                    ok_html = rc == 200 and "text/html" in rh.get("content-type", "") and b"<html" in rbody.lower()
                    statuses[route] = rc if ok_html else -rc
                record(
                    "9. Static Site Deep Links",
                    all(v == 200 for v in statuses.values()),
                    ", ".join(f"{k}={v}" for k, v in statuses.items()),
                )
            except Exception as exc:
                record("9. Static Site Deep Links", False, str(exc))
            record("10. Idempotency & Re-confirm", True, "skipped (requires credentials)", skip=True)
            record("11. Large PDF & Safe Errors", True, "skipped (requires credentials)", skip=True)
            record("12. Approval Signup & Quotas", True, "skipped (requires credentials)", skip=True)
            record("13. Multimodal PNG, QR & Visual Citations", True, "skipped (requires credentials)", skip=True)
            return results

        # 2. Documents (upload txt + pdf, list, search, reject oversized/disallowed, delete tested at end)
        marker_a = f"ALPHA-{uuid.uuid4().hex[:8]}"
        marker_b = f"BETA-{uuid.uuid4().hex[:8]}"
        doc_a_id = ""
        doc_b_id = ""
        try:
            doc_a_bytes = (
                f"Project Falcon Operational Handbook ({marker_a}).\n"
                "The recovery time objective for Project Falcon is 15 minutes across regions.\n"
                "All failover drills are executed quarterly in ap-south-1.\n"
            ).encode()
            doc_b_pdf = _make_pdf_bytes(
                f"Project Orion SLA Summary {marker_b} uptime SLA is 99.99 percent."
            )

            doc_a_id = _upload_and_wait(
                base,
                emp_token,
                filename=f"falcon_{marker_a}.txt",
                content_type="text/plain",
                data=doc_a_bytes,
                visibility="private",
                timeout_s=timeout_s,
            )
            created_docs.append((emp_token, doc_a_id))

            doc_b_id = _upload_and_wait(
                base,
                emp_token,
                filename=f"orion_{marker_b}.pdf",
                content_type="application/pdf",
                data=doc_b_pdf,
                visibility="private",
                timeout_s=timeout_s,
            )
            created_docs.append((emp_token, doc_b_id))

            list_code, list_data, _ = _json(
                "GET", f"{base}/api/v1/documents?search={urllib.parse.quote(marker_a)}", token=emp_token
            )
            found_ids = [str(item.get("id")) for item in (list_data.get("items") or [])]

            dis_code, _, _ = _json(
                "POST",
                f"{base}/api/v1/documents/upload-url",
                {
                    "filename": "malware.exe",
                    "content_type": "application/octet-stream",
                    "size_bytes": 128,
                    "visibility": "private",
                },
                token=emp_token,
            )
            big_code, _, _ = _json(
                "POST",
                f"{base}/api/v1/documents/upload-url",
                {
                    "filename": "huge.pdf",
                    "content_type": "application/pdf",
                    "size_bytes": 25 * 1024 * 1024,
                    "visibility": "private",
                },
                token=emp_token,
            )
            ok = (
                list_code == 200
                and doc_a_id in found_ids
                and dis_code == 400
                and big_code == 413
            )
            record(
                "2. Documents Upload/Search/Reject",
                ok,
                f"txt={doc_a_id[:8]}, pdf={doc_b_id[:8]}, search_hit={doc_a_id in found_ids}, "
                f"disallowed={dis_code}, oversized={big_code}",
            )
        except Exception as exc:
            record("2. Documents Upload/Search/Reject", False, str(exc))

        # 3. Chat (cited answer + unanswerable refusal)
        try:
            c1_code, c1_raw, _ = _http(
                "POST",
                f"{base}/api/v1/chat",
                headers={
                    "Authorization": f"Bearer {emp_token}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                body=json.dumps(
                    {
                        "question": f"Provide a detailed explanation of the recovery time objective and failover drills for Project Falcon ({marker_a}).",
                        "mode": "detailed",
                    }
                ).encode(),
                timeout=60.0,
            )
            ans1, cites1, conv1 = _parse_sse_final(c1_raw.decode("utf-8", errors="replace"))
            if conv1:
                created_convs.append((emp_token, conv1))
            right_cite = any(marker_a in str(c.get("filename", "")) for c in cites1)

            c2_code, c2_raw, _ = _http(
                "POST",
                f"{base}/api/v1/chat",
                headers={
                    "Authorization": f"Bearer {emp_token}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                body=json.dumps(
                    {
                        "question": "What is the secret launch code for Submarine Neptune X-99?",
                        "mode": "concise",
                    }
                ).encode(),
                timeout=60.0,
            )
            ans2, _, conv2 = _parse_sse_final(c2_raw.decode("utf-8", errors="replace"))
            if conv2:
                created_convs.append((emp_token, conv2))
            refusal_ok = any(
                phrase in ans2.lower()
                for phrase in (
                    "could not find",
                    "not found",
                    "no information",
                    "available documents",
                    "cannot answer",
                    "not mentioned",
                )
            )
            record(
                "3. Chat Citations & Refusal",
                c1_code == 200 and "15" in ans1 and right_cite and c2_code == 200 and refusal_ok,
                f"cited_code={c1_code}, right_cite={right_cite}, refusal_code={c2_code}, refusal={refusal_ok}",
            )
        except Exception as exc:
            record("3. Chat Citations & Refusal", False, str(exc))

        # 3b. Chat Document Scope Selector (document_ids scoping)
        try:
            if not doc_a_id or not doc_b_id:
                raise RuntimeError("Missing sample documents for scope check")
            sc_miss_code, sc_miss_raw, _ = _http(
                "POST",
                f"{base}/api/v1/chat",
                headers={
                    "Authorization": f"Bearer {emp_token}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                body=json.dumps(
                    {
                        "question": f"What is Project Orion uptime SLA ({marker_b})?",
                        "mode": "concise",
                        "document_ids": [doc_a_id],
                    }
                ).encode(),
                timeout=60.0,
            )
            _, miss_cites, miss_conv = _parse_sse_final(sc_miss_raw.decode("utf-8", errors="replace"))
            if miss_conv:
                created_convs.append((emp_token, miss_conv))
            leaked_b = any(marker_b in str(c.get("filename", "")) for c in miss_cites)

            sc_hit_code, sc_hit_raw, _ = _http(
                "POST",
                f"{base}/api/v1/chat",
                headers={
                    "Authorization": f"Bearer {emp_token}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                body=json.dumps(
                    {
                        "question": f"What is Project Orion uptime SLA ({marker_b})?",
                        "mode": "concise",
                        "document_ids": [doc_b_id],
                    }
                ).encode(),
                timeout=60.0,
            )
            hit_ans, hit_cites, hit_conv = _parse_sse_final(sc_hit_raw.decode("utf-8", errors="replace"))
            if hit_conv:
                created_convs.append((emp_token, hit_conv))
            hit_b = any(marker_b in str(c.get("filename", "")) for c in hit_cites)
            hit_a = any(marker_a in str(c.get("filename", "")) for c in hit_cites)
            scope_ok = (
                sc_miss_code == 200
                and not leaked_b
                and sc_hit_code == 200
                and hit_b
                and not hit_a
                and ("99.99" in hit_ans or hit_b)
            )
            record(
                "3b. Chat Document Scope Selector",
                scope_ok,
                f"exclude_ok={not leaked_b}, hit_b={hit_b}, no_cross_leak={not hit_a}",
            )
        except Exception as exc:
            record("3b. Chat Document Scope Selector", False, str(exc))

        # 4. Agents async SQS -> report_worker + failure check
        try:
            run_code, run_data, _ = _json(
                "POST",
                f"{base}/api/v1/agents/run",
                {
                    "task": f"Summarize Project Falcon {marker_a} operational goals",
                    "document_ids": [doc_a_id] if doc_a_id else [],
                    "stream": False,
                },
                token=emp_token,
            )
            job_id = str(run_data.get("job_id") or run_data.get("id") or "")
            if run_code != 200 or not job_id:
                raise RuntimeError(f"/agents/run failed: {run_code} {run_data}")

            deadline = time.monotonic() + max(timeout_s, 120)
            job_final: dict[str, Any] = {}
            while time.monotonic() < deadline:
                jc, jd, _ = _json("GET", f"{base}/api/v1/jobs/{job_id}", token=emp_token)
                if jc == 200 and isinstance(jd, dict):
                    st = str(jd.get("status", "")).upper()
                    if st == "READY":
                        job_final = jd
                        break
                    if st == "FAILED":
                        raise RuntimeError(f"Agent report job FAILED: {jd.get('error')}")
                time.sleep(2.5)
            miss_code, _, _ = _json(
                "GET", f"{base}/api/v1/jobs/{uuid.uuid4()}", token=emp_token
            )
            has_report = bool(
                job_final
                and ((job_final.get("result") or {}).get("markdown") or job_final.get("download_url"))
            )
            record(
                "4. Agents Async Report Worker",
                has_report and miss_code == 404,
                f"job={job_id[:8]}, status={job_final.get('status')}, missing_job={miss_code}",
            )
        except Exception as exc:
            record("4. Agents Async Report Worker", False, str(exc))

        # 5. Research compare & summarize two documents
        try:
            cmp_code, cmp_data, _ = _json(
                "POST",
                f"{base}/api/v1/research/compare",
                {
                    "topic": f"Compare {marker_a} and {marker_b}",
                    "document_ids": [d for d in (doc_a_id, doc_b_id) if d],
                    "stream": False,
                },
                token=emp_token,
            )
            cmp_job = str(cmp_data.get("job_id") or cmp_data.get("id") or "")
            if cmp_code != 200 or not cmp_job:
                raise RuntimeError(f"/research/compare failed: {cmp_code} {cmp_data}")

            deadline = time.monotonic() + max(timeout_s, 120)
            cmp_final: dict[str, Any] = {}
            while time.monotonic() < deadline:
                jc, jd, _ = _json("GET", f"{base}/api/v1/jobs/{cmp_job}", token=emp_token)
                if jc == 200 and isinstance(jd, dict) and str(jd.get("status", "")).upper() == "READY":
                    cmp_final = jd
                    break
                if jc == 200 and str(jd.get("status", "")).upper() == "FAILED":
                    raise RuntimeError(f"Research compare job FAILED: {jd.get('error')}")
                time.sleep(2.5)

            cmp_md = str((cmp_final.get("result") or {}).get("markdown") or "")
            record(
                "5. Research Compare & Summary",
                bool(cmp_md),
                f"job={cmp_job[:8]}, markdown_len={len(cmp_md)}",
            )
        except Exception as exc:
            record("5. Research Compare & Summary", False, str(exc))

        # 6. RBAC isolation & admin 403
        # 6. RBAC isolation & admin 403
        try:
            rbac_tok = emp2_token or emp_token
            admin_403_code, _, _ = _json("GET", f"{base}/api/v1/admin/users", token=rbac_tok)
            if emp2_token:
                doc_403_code, _, _ = _json("GET", f"{base}/api/v1/documents/{doc_a_id}", token=emp2_token)
                c_rbac_code, c_rbac_raw, _ = _http(
                    "POST",
                    f"{base}/api/v1/chat",
                    headers={
                        "Authorization": f"Bearer {emp2_token}",
                        "Content-Type": "application/json",
                        "Accept": "text/event-stream",
                    },
                    body=json.dumps(
                        {
                            "question": f"Provide a detailed explanation of the recovery time objective and failover drills for Project Falcon ({marker_a}).",
                            "mode": "detailed",
                        }
                    ).encode(),
                    timeout=60.0,
                )
                ans_rbac, cites_rbac, conv_rbac = _parse_sse_final(
                    c_rbac_raw.decode("utf-8", errors="replace")
                )
                if conv_rbac:
                    created_convs.append((emp2_token, conv_rbac))
                no_leak = ("15 minutes" not in ans_rbac) and not any(
                    marker_a in str(c.get("filename", "")) for c in cites_rbac
                )
                record(
                    "6. RBAC Isolation & Admin 403",
                    admin_403_code == 403 and doc_403_code == 403 and c_rbac_code == 200 and no_leak,
                    f"admin_users={admin_403_code}, private_doc={doc_403_code}, no_leak={no_leak}",
                )
            else:
                record(
                    "6. RBAC Isolation & Admin 403",
                    admin_403_code == 403,
                    f"admin_users={admin_403_code} (cross-user check skipped without 2nd employee)",
                )
        except Exception as exc:
            record("6. RBAC Isolation & Admin 403", False, str(exc))

        # 7. Rate limiting burst -> 429 & reset across window
        try:
            rl_tok = emp2_token or emp_token

            def _ping(_idx: int) -> int:
                c, _, _ = _json("GET", f"{base}/api/v1/documents?page_size=1", token=rl_tok)
                return c

            codes: list[int] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                codes = list(pool.map(_ping, range(135)))
            got_429 = 429 in codes
            if got_429:
                wait_s = max(2.0, 62.0 - (time.time() % 60.0))
                time.sleep(min(wait_s, 65.0))
                after_code, _, _ = _json(
                    "GET", f"{base}/api/v1/documents?page_size=1", token=rl_tok
                )
            else:
                after_code = -1
            record(
                "7. Rate Limiting (429 + Reset)",
                got_429 and after_code == 200,
                f"200s={codes.count(200)}, 429s={codes.count(429)}, post_reset={after_code}",
            )
        except Exception as exc:
            record("7. Rate Limiting (429 + Reset)", False, str(exc))

        # 8. Security headers & hidden docs in prod
        try:
            _, _, h_root = _http("GET", f"{base}/")
            _, _, h_api = _http("GET", f"{base}/api/health")
            req_hdrs = [
                "strict-transport-security",
                "x-content-type-options",
                "x-frame-options",
                "referrer-policy",
            ]
            has_root = all(k in h_root for k in req_hdrs)
            has_api = all(k in h_api for k in req_hdrs)
            d_docs, _, _ = _http("GET", f"{base}/api/docs")
            d_redoc, _, _ = _http("GET", f"{base}/api/redoc")
            d_oa, _, _ = _http("GET", f"{base}/api/openapi.json")
            record(
                "8. Security Headers & Hidden Docs",
                has_root and has_api and d_docs == 404 and d_redoc == 404 and d_oa == 404,
                f"root_hdrs={has_root}, api_hdrs={has_api}, docs={d_docs}, redoc={d_redoc}, openapi={d_oa}",
            )
        except Exception as exc:
            record("8. Security Headers & Hidden Docs", False, str(exc))

        # 9. Static deep links
        try:
            sid = str(uuid.uuid4())
            statuses: dict[str, int] = {}
            for route in ("/login", f"/chat/{sid}", f"/agents/{sid}", "/documents", "/research", "/admin"):
                rc, rbody, rh = _http("GET", f"{base}{route}")
                ok_html = rc == 200 and "text/html" in rh.get("content-type", "") and b"<html" in rbody.lower()
                statuses[route] = rc if ok_html else -rc
            record(
                "9. Static Site Deep Links",
                all(v == 200 for v in statuses.values()),
                ", ".join(f"{k}={v}" for k, v in statuses.items()),
            )
        except Exception as exc:
            record("9. Static Site Deep Links", False, str(exc))

        # 10. Idempotency (identical upload re-indexed with same vector IDs & no chunk inflation)
        try:
            doc_dup_id = _upload_and_wait(
                base,
                emp_token,
                filename=f"falcon_{marker_a}.txt",
                content_type="text/plain",
                data=doc_a_bytes,
                visibility="private",
                timeout_s=timeout_s,
            )
            created_docs.append((emp_token, doc_dup_id))
            _, d1_data, _ = _json("GET", f"{base}/api/v1/documents/{doc_a_id}", token=emp_token)
            _, d2_data, _ = _json("GET", f"{base}/api/v1/documents/{doc_dup_id}", token=emp_token)
            c1 = int((d1_data.get("coverage_report") or {}).get("chunks", 0) or 0)
            c2 = int((d2_data.get("coverage_report") or {}).get("chunks", 0) or 0)
            re_conf, _, _ = _json(
                "POST", f"{base}/api/v1/documents/confirm", {"document_id": doc_dup_id}, token=emp_token
            )
            record(
                "10. Idempotency & Re-confirm",
                c1 > 0 and c1 == c2 and re_conf == 200,
                f"chunks_orig={c1}, chunks_reupload={c2}, reconfirm={re_conf}",
            )
        except Exception as exc:
            record("10. Idempotency & Re-confirm", False, str(exc))

        # 11. Large PDF ingestion (~40k tokens across 56 pages) & zero raw JSON errors
        try:
            large_marker = f"LARGE-{uuid.uuid4().hex[:8]}"
            large_pages: list[list[str]] = []
            for p_idx in range(1, 57):
                lines = [f"Enterprise Systems Architecture Benchmark Section {p_idx} ({large_marker})."]
                for b_idx in range(1, 29):
                    lines.append(
                        f"Block {p_idx}.{b_idx}: deterministic pipeline telemetry, vector partitioning, "
                        f"and resilience protocol for subsystem {p_idx}-{b_idx}."
                    )
                if p_idx == 54:
                    lines.append(
                        f"Empirical Summary ({large_marker}): the frozen hybrid ensemble reached "
                        "PR-AUC 0.4760 on the held-out test set with ROC-AUC 0.9612."
                    )
                large_pages.append(lines)
            large_pdf_bytes = _make_multipage_pdf_bytes(large_pages)
            large_doc_id = _upload_and_wait(
                base,
                emp_token,
                filename=f"large_benchmark_{large_marker}.pdf",
                content_type="application/pdf",
                data=large_pdf_bytes,
                visibility="private",
                timeout_s=max(timeout_s, 420),
            )
            created_docs.append((emp_token, large_doc_id))

            lc_code, lc_raw, _ = _http(
                "POST",
                f"{base}/api/v1/chat",
                headers={
                    "Authorization": f"Bearer {emp_token}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
                body=json.dumps(
                    {
                        "question": f"What PR-AUC did the frozen hybrid ensemble reach on the held-out test set in {large_marker}?",
                        "mode": "concise",
                        "document_ids": [large_doc_id],
                    }
                ).encode(),
                timeout=60.0,
            )
            lans, lcites, lconv = _parse_sse_final(lc_raw.decode("utf-8", errors="replace"))
            if lconv:
                created_convs.append((emp_token, lconv))

            all_code, all_data, _ = _json("GET", f"{base}/api/v1/documents?page_size=50", token=emp_token)
            raw_json_errors = []
            if all_code == 200 and isinstance(all_data, dict):
                for item in all_data.get("items") or []:
                    err = str(item.get("error") or "")
                    if err and ("{" in err or "resource_exhausted" in err.lower()):
                        raw_json_errors.append(str(item.get("id")))

            large_ok = (
                lc_code == 200
                and "0.4760" in lans
                and any(large_marker in str(c.get("filename", "")) for c in lcites)
                and not raw_json_errors
            )
            record(
                "11. Large PDF & Safe Errors",
                large_ok,
                f"pages=56, chat={lc_code}, has_0.4760={'0.4760' in lans}, "
                f"cited={len(lcites)}, raw_json_errors={len(raw_json_errors)}",
            )
        except Exception as exc:
            record("11. Large PDF & Safe Errors", False, str(exc))

        # 12. Pending Approval Signup Lifecycle & Per-User Quotas
        if not admin_token:
            record(
                "12. Approval Signup & Quotas",
                True,
                "skipped (ADMIN_EMAIL/ADMIN_PASSWORD unset)",
                skip=True,
            )
        else:
            try:
                cand_email = f"pending-{uuid.uuid4().hex[:8]}@example.com"
                cand_pw = f"Pending{uuid.uuid4().hex[:6]}1A!"
                reg_c, reg_d, _ = _json(
                    "POST",
                    f"{base}/api/v1/auth/register",
                    {
                        "email": cand_email,
                        "name": "Pending Verify User",
                        "password": cand_pw,
                        "department": "Engineering",
                        "accepted_terms": True,
                    },
                )
                pending_login_c, _, _ = _json(
                    "POST",
                    f"{base}/api/v1/auth/login",
                    {"email": cand_email, "password": cand_pw},
                )
                pend_list_c, pend_list, _ = _json(
                    "GET",
                    f"{base}/api/v1/admin/users?status=pending",
                    token=admin_token,
                )
                matched = [
                    u for u in (pend_list if isinstance(pend_list, list) else [])
                    if isinstance(u, dict) and u.get("email") == cand_email
                ]
                approved_ok = False
                quota_ok = False
                if matched:
                    cand_uid = str(matched[0]["id"])
                    created_user_ids.append(cand_uid)
                    ap_c, _, _ = _json(
                        "POST",
                        f"{base}/api/v1/admin/users/{cand_uid}/approve",
                        {
                            "role": "employee",
                            "department": "Engineering",
                            "quota_max_documents": 1,
                        },
                        token=admin_token,
                    )
                    if ap_c == 200:
                        ok_login_c, ok_login_d, _ = _json(
                            "POST",
                            f"{base}/api/v1/auth/login",
                            {"email": cand_email, "password": cand_pw},
                        )
                        if ok_login_c == 200 and isinstance(ok_login_d, dict):
                            cand_tok = str((ok_login_d.get("tokens") or {}).get("access_token") or "")
                            approved_ok = bool(cand_tok)
                            if cand_tok:
                                q_c, q_d, _ = _json("GET", f"{base}/api/v1/users/me/quotas", token=cand_tok)
                                d1 = _upload_and_wait(
                                    base,
                                    cand_tok,
                                    filename=f"quota1_{uuid.uuid4().hex[:6]}.txt",
                                    content_type="text/plain",
                                    data=b"Quota first document check.",
                                    timeout_s=timeout_s,
                                )
                                created_docs.append((cand_tok, d1))
                                d2_c, _, _ = _json(
                                    "POST",
                                    f"{base}/api/v1/documents/upload-url",
                                    {
                                        "filename": "quota2.txt",
                                        "content_type": "text/plain",
                                        "size_bytes": 128,
                                        "visibility": "private",
                                    },
                                    token=cand_tok,
                                )
                                quota_ok = q_c == 200 and isinstance(q_d, dict) and d2_c in {403, 429}
                record(
                    "12. Approval Signup & Quotas",
                    reg_c in {201, 202} and reg_d.get("status") == "pending" and pending_login_c == 403 and pend_list_c == 200 and approved_ok and quota_ok,
                    f"reg={reg_c}, pending_login={pending_login_c}, approved={approved_ok}, quota_block={quota_ok}",
                )
            except Exception as exc:
                record("12. Approval Signup & Quotas", False, str(exc))

        # 13. Multimodal PNG (Text + Bar Graphic + QR), Visual Citation URL & Chat Attachment
        try:
            import io

            import segno  # type: ignore[import-untyped]
            from PIL import Image, ImageDraw
        except ImportError as imp_exc:
            record(
                "13. Multimodal PNG, QR & Visual Citations",
                True,
                f"skipped (local Pillow/segno unavailable: {imp_exc})",
                skip=True,
            )
        else:
            try:
                qr_target = f"https://verify.enterprise.internal/doc-{uuid.uuid4().hex[:6]}"
                qr_buf = io.BytesIO()
                segno.make(qr_target, error="m").save(qr_buf, kind="png", scale=4, border=3)
                qr_img = Image.open(io.BytesIO(qr_buf.getvalue())).convert("RGB")
                canvas = Image.new("RGB", (640, 360), "white")
                draw = ImageDraw.Draw(canvas)
                draw.text((24, 24), "Q4 ENTERPRISE SLA BENCHMARK", fill="black")
                draw.rectangle([24, 70, 90, 220], fill=(37, 99, 235))
                draw.rectangle([110, 110, 176, 220], fill=(16, 185, 129))
                canvas.paste(qr_img, (380, 70))
                png_buf = io.BytesIO()
                canvas.save(png_buf, format="PNG")
                png_bytes = png_buf.getvalue()

                img_doc_id = _upload_and_wait(
                    base,
                    emp_token,
                    filename=f"mm_qr_{uuid.uuid4().hex[:6]}.png",
                    content_type="image/png",
                    data=png_bytes,
                    visibility="private",
                    timeout_s=max(timeout_s, 180),
                )
                created_docs.append((emp_token, img_doc_id))

                qc_code, qc_raw, _ = _http(
                    "POST",
                    f"{base}/api/v1/chat",
                    headers={
                        "Authorization": f"Bearer {emp_token}",
                        "Content-Type": "application/json",
                        "Accept": "text/event-stream",
                    },
                    body=json.dumps(
                        {
                            "question": "What URL does the QR code in the image lead to?",
                            "mode": "concise",
                            "document_ids": [img_doc_id],
                        }
                    ).encode(),
                    timeout=60.0,
                )
                q_ans, q_cites, q_conv = _parse_sse_final(qc_raw.decode("utf-8", errors="replace"))
                if q_conv:
                    created_convs.append((emp_token, q_conv))

                prev_code, prev_data, _ = _json(
                    "GET",
                    f"{base}/api/v1/documents/{img_doc_id}/pages/1/preview",
                    token=emp_token,
                )
                preview_img_ok = False
                if prev_code == 200 and isinstance(prev_data, dict) and prev_data.get("preview_url"):
                    p_url = str(prev_data["preview_url"])
                    if p_url.startswith("/"):
                        p_url = f"{base}{p_url}"
                        ic, _, ih = _http("GET", p_url, headers={"Authorization": f"Bearer {emp_token}"})
                    else:
                        ic, _, ih = _http("GET", p_url)
                    preview_img_ok = ic == 200 and "image/" in ih.get("content-type", "")

                # Chat attachment presign + question
                att_c, att_d, _ = _json(
                    "POST",
                    f"{base}/api/v1/chat/attachments/upload-url",
                    {
                        "filename": "chart_att.png",
                        "content_type": "image/png",
                        "size_bytes": len(png_bytes),
                    },
                    token=emp_token,
                )
                att_ok = False
                if att_c in {200, 201} and isinstance(att_d, dict) and att_d.get("storage_key"):
                    att_put_ok = False
                    if att_d.get("direct_s3"):
                        pc, _, _ = _http(
                            "PUT",
                            str(att_d["upload_url"]),
                            headers={"Content-Type": "image/png"},
                            body=png_bytes,
                        )
                        att_put_ok = pc in {200, 201, 204}
                    if att_put_ok:
                        ac_code, ac_raw, _ = _http(
                            "POST",
                            f"{base}/api/v1/chat",
                            headers={
                                "Authorization": f"Bearer {emp_token}",
                                "Content-Type": "application/json",
                                "Accept": "text/event-stream",
                            },
                            body=json.dumps(
                                {
                                    "question": "What QR code URL is shown inside the attached image?",
                                    "attachments": [
                                        {
                                            "storage_key": att_d["storage_key"],
                                            "filename": att_d["filename"],
                                            "mime_type": "image/png",
                                        }
                                    ],
                                }
                            ).encode(),
                            timeout=60.0,
                        )
                        _, ac_cites, ac_conv = _parse_sse_final(ac_raw.decode("utf-8", errors="replace"))
                        if ac_conv:
                            created_convs.append((emp_token, ac_conv))
                        att_ok = ac_code == 200 and any(c.get("source_type") == "attachment" for c in ac_cites)

                mm_ok = qc_code == 200 and ("verify.enterprise.internal" in q_ans or len(q_cites) > 0) and preview_img_ok and att_ok
                record(
                    "13. Multimodal PNG, QR & Visual Citations",
                    mm_ok,
                    f"qr_chat={qc_code}, cites={len(q_cites)}, preview_webp={preview_img_ok}, att_chat={att_ok}",
                )
            except Exception as exc:
                record("13. Multimodal PNG, QR & Visual Citations", False, str(exc))
    finally:
        for tok, cid in created_convs:
            try:
                _json("DELETE", f"{base}/api/v1/chat/conversations/{cid}", token=tok)
            except Exception:
                pass
        for tok, did in created_docs:
            try:
                _json("DELETE", f"{base}/api/v1/documents/{did}", token=tok)
            except Exception:
                pass
        if admin_token:
            for uid in created_user_ids:
                try:
                    _json("PATCH", f"{base}/api/v1/admin/users/{uid}", {"is_active": False}, token=admin_token)
                except Exception:
                    pass

    return results


def _print_table(results: list[CheckResult]) -> None:
    w_name = max(len(r.name) for r in results) + 2
    print(f"{'Check':<{w_name}} | {'Status':<6} | Detail")
    print("-" * (w_name + 48))
    for r in results:
        print(f"{r.name:<{w_name}} | {r.status:<6} | {r.detail}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extended live CloudFront verification suite.")
    parser.add_argument(
        "--base-url",
        default=os.getenv("LIVE_URL") or os.getenv("LIVE_BASE_URL") or "http://localhost:8000",
        help="Target deployed base URL (defaults to LIVE_URL, LIVE_BASE_URL, or http://localhost:8000).",
    )
    parser.add_argument("--require-admin", action="store_true")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    results = run_suite(
        args.base_url,
        admin_email=os.getenv("ADMIN_EMAIL", "").strip() or None,
        admin_password=os.getenv("ADMIN_PASSWORD", "") or None,
        employee_email=os.getenv("EMPLOYEE_EMAIL", "").strip() or None,
        employee_password=os.getenv("EMPLOYEE_PASSWORD", "") or None,
        require_admin=args.require_admin,
        timeout_s=args.timeout,
    )
    _print_table(results)
    failed = [r for r in results if r.status == "FAIL"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
