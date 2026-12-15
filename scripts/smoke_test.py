"""End-to-end live smoke test for local or CloudFront+Lambda deployments."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any


def _request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 30.0,
) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(), dict(resp.headers.items())
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(), dict(exc.headers.items())


def _json_request(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    timeout: float = 30.0,
) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    body: bytes | None = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status_code, raw, _ = _request(method, url, headers=headers, body=body, timeout=timeout)
    if not raw:
        return status_code, {}
    try:
        return status_code, json.loads(raw.decode("utf-8"))
    except Exception:
        return status_code, raw.decode("utf-8", errors="replace")


def _build_multipart_body(
    field_name: str,
    filename: str,
    content_type: str,
    data: bytes,
    extra_fields: dict[str, str] | None = None,
) -> tuple[str, bytes]:
    boundary = f"----SmokeTestBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in (extra_fields or {}).items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field_name}"; '
            f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'
        ).encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return f"multipart/form-data; boundary={boundary}", b"".join(parts)


def run_smoke_test(base_url: str, *, email: str | None, password: str | None, timeout_s: int) -> int:
    base = base_url.rstrip("/")

    # 1. Health & readiness
    code, health = _json_request("GET", f"{base}/api/health")
    if code != 200:
        code, health = _json_request("GET", f"{base}/health")
    if code != 200 or not isinstance(health, dict) or health.get("status") not in {"ok", "healthy"}:
        print(f"FAIL: /health returned {code}: {health}", file=sys.stderr)
        return 1
    print(f"PASS: /health -> {health}")

    code, ready = _json_request("GET", f"{base}/api/ready")
    if code != 200:
        code, ready = _json_request("GET", f"{base}/ready")
    if code != 200 or not isinstance(ready, dict) or not ready.get("ready"):
        print(f"FAIL: /ready returned {code}: {ready}", file=sys.stderr)
        return 1
    print(f"PASS: /ready -> {ready}")

    # 2. Authenticate (login if provided; if registration is invite/approval in AWS mode, verify guard + UI routes)
    cfg_code, cfg_data = _json_request("GET", f"{base}/api/v1/auth/config")
    reg_enabled = (
        bool(cfg_data.get("registration_enabled", True))
        if (cfg_code == 200 and isinstance(cfg_data, dict))
        else True
    )
    reg_mode = (
        str(cfg_data.get("registration_mode") or ("open" if reg_enabled else "invite"))
        if (cfg_code == 200 and isinstance(cfg_data, dict))
        else "open"
    )
    if email and password:
        code, auth_data = _json_request(
            "POST", f"{base}/api/v1/auth/login", {"email": email, "password": password}
        )
    elif reg_mode in {"invite", "approval"}:
        cand_email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
        cand_pw = f"SmokePass{uuid.uuid4().hex[:6]}1A!"
        if reg_mode == "invite":
            reg_code, _ = _json_request(
                "POST",
                f"{base}/api/v1/auth/register",
                {
                    "email": cand_email,
                    "name": "Smoke Test User",
                    "password": cand_pw,
                    "department": "Engineering",
                    "accepted_terms": True,
                },
            )
            if reg_code != 403:
                print(f"FAIL: expected /auth/register to return 403, got {reg_code}", file=sys.stderr)
                return 1
            print("PASS: public registration invite-only in production (HTTP 403)")
        else:
            # Verify strong-password validation works cleanly in approval mode without leaving orphan pending users
            weak_code, _ = _json_request(
                "POST",
                f"{base}/api/v1/auth/register",
                {
                    "email": cand_email,
                    "name": "Smoke Test User",
                    "password": "short",
                    "department": "Engineering",
                },
            )
            if weak_code != 422:
                print(f"FAIL: expected weak signup validation HTTP 422, got {weak_code}", file=sys.stderr)
                return 1
            print("PASS: approval-based signup active and input validation enforced (HTTP 422)")
        sample_id = str(uuid.uuid4())
        for route in ("/", "/login", "/terms", "/privacy", "/admin", f"/chat/{sample_id}", f"/agents/{sample_id}", "/documents"):
            r_code, r_body, r_hdrs = _request("GET", f"{base}{route}")
            r_ct = str(r_hdrs.get("Content-Type", r_hdrs.get("content-type", ""))).lower()
            if r_code != 200 or "text/html" not in r_ct or b"<html" not in r_body.lower():
                print(f"FAIL: static route {route} returned {r_code} ({r_ct})", file=sys.stderr)
                return 1
        print("PASS: static routes and deep links returned HTTP 200 (auth upload skipped without credentials)")
        return 0
    else:
        smoke_email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
        smoke_pass = f"SmokePass{uuid.uuid4().hex[:6]}1"
        code, auth_data = _json_request(
            "POST",
            f"{base}/api/v1/auth/register",
            {
                "email": smoke_email,
                "name": "Smoke Test User",
                "password": smoke_pass,
                "department": "Engineering",
            },
        )
    if code not in {200, 201} or not isinstance(auth_data, dict):
        print(f"FAIL: authentication returned {code}: {auth_data}", file=sys.stderr)
        return 1

    token = str((auth_data.get("tokens") or {}).get("access_token") or "")
    if not token:
        print("FAIL: authentication response did not contain tokens.access_token", file=sys.stderr)
        return 1
    print("PASS: authenticated against /api/v1/auth")

    # 3. Upload tiny text document (pre-signed S3 PUT + /confirm, falling back to /upload in local mode)
    marker = f"SMOKE-VERIFY-{uuid.uuid4().hex[:10]}"
    doc_bytes = (
        f"Enterprise Smoke Verification Document.\nUnique smoke marker: {marker}.\n"
        "Quarterly uptime target is 99.95 percent across all serverless services.\n"
    ).encode()
    doc_id = ""
    code, presign = _json_request(
        "POST",
        f"{base}/api/v1/documents/upload-url",
        {
            "filename": "smoke_verify.txt",
            "content_type": "text/plain",
            "size_bytes": len(doc_bytes),
            "visibility": "private",
        },
        token=token,
    )
    if code in {200, 201} and isinstance(presign, dict) and presign.get("upload_url"):
        doc_id = str(presign["document_id"])
        put_code, put_body, _ = _request(
            "PUT",
            str(presign["upload_url"]),
            headers={"Content-Type": "text/plain"},
            body=doc_bytes,
        )
        if put_code not in {200, 201, 204}:
            print(
                f"FAIL: pre-signed S3 PUT returned {put_code}: {put_body!r}",
                file=sys.stderr,
            )
            return 1
        conf_code, conf_data = _json_request(
            "POST",
            f"{base}/api/v1/documents/confirm",
            {"document_id": doc_id},
            token=token,
        )
        if conf_code != 200:
            print(f"FAIL: /documents/confirm returned {conf_code}: {conf_data}", file=sys.stderr)
            return 1
        print(f"PASS: uploaded + confirmed via S3 pre-signed URL (doc_id={doc_id})")
    else:
        ct, mp_body = _build_multipart_body(
            "files",
            "smoke_verify.txt",
            "text/plain",
            doc_bytes,
            {"visibility": "private"},
        )
        up_code, up_raw, _ = _request(
            "POST",
            f"{base}/api/v1/documents/upload",
            headers={"Authorization": f"Bearer {token}", "Content-Type": ct},
            body=mp_body,
        )
        if up_code not in {200, 201}:
            print(
                f"FAIL: /documents/upload returned {up_code}: {up_raw.decode('utf-8', 'replace')}",
                file=sys.stderr,
            )
            return 1
        up_list = json.loads(up_raw.decode("utf-8"))
        doc_id = str(up_list[0]["id"])
        print(f"PASS: uploaded via multipart endpoint (doc_id={doc_id})")

    # 4. Poll job/document until indexed/READY
    deadline = time.monotonic() + timeout_s
    final_status = ""
    while time.monotonic() < deadline:
        j_code, j_data = _json_request("GET", f"{base}/api/v1/jobs/{doc_id}", token=token)
        if j_code == 200 and isinstance(j_data, dict):
            final_status = str(j_data.get("status", "")).lower()
            if final_status in {"ready", "indexed"}:
                break
            if final_status == "failed":
                print(f"FAIL: ingestion job failed: {j_data}", file=sys.stderr)
                return 1
        d_code, d_data = _json_request("GET", f"{base}/api/v1/documents/{doc_id}", token=token)
        if d_code == 200 and isinstance(d_data, dict):
            final_status = str(d_data.get("status", "")).lower()
            if final_status in {"ready", "indexed"}:
                break
            if final_status == "failed":
                print(f"FAIL: document ingestion failed: {d_data}", file=sys.stderr)
                return 1
        time.sleep(2.0)
    else:
        print(
            f"FAIL: document {doc_id} did not become indexed within {timeout_s}s "
            f"(last status={final_status!r})",
            file=sys.stderr,
        )
        return 1
    print(f"PASS: document {doc_id} indexed (status={final_status})")

    # 5. Ask a RAG question via /api/v1/chat and verify SSE + citation payload
    chat_code, chat_raw, _ = _request(
        "POST",
        f"{base}/api/v1/chat",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
        body=json.dumps(
            {
                "question": f"What is the quarterly uptime target mentioned alongside {marker}?",
                "mode": "concise",
            }
        ).encode(),
        timeout=60.0,
    )
    chat_text = chat_raw.decode("utf-8", errors="replace")
    if chat_code != 200 or ("citations" not in chat_text and "event: final" not in chat_text):
        print(f"FAIL: /chat returned {chat_code} without expected SSE payload", file=sys.stderr)
        return 1
    print("PASS: /api/v1/chat streamed answer with citations payload")

    # 6. Static UI deep-link refresh check (when serving frontend HTML such as CloudFront)
    root_code, root_body, root_headers = _request("GET", f"{base}/")
    ct_root = str(root_headers.get("Content-Type", root_headers.get("content-type", ""))).lower()
    if root_code == 200 and "text/html" in ct_root and b"<html" in root_body.lower():
        sample_id = str(uuid.uuid4())
        for route in (f"/chat/{sample_id}", f"/agents/{sample_id}", "/documents"):
            r_code, r_body, r_hdrs = _request("GET", f"{base}{route}")
            r_ct = str(r_hdrs.get("Content-Type", r_hdrs.get("content-type", ""))).lower()
            if r_code != 200 or "text/html" not in r_ct or b"<html" not in r_body.lower():
                print(
                    f"FAIL: deep-link route {route} returned status={r_code} content-type={r_ct}",
                    file=sys.stderr,
                )
                return 1
        print("PASS: static deep links (/chat/<uuid>, /agents/<uuid>, /documents) returned HTTP 200")

    # 7. Cleanup test document
    del_code, del_data = _json_request(
        "DELETE", f"{base}/api/v1/documents/{doc_id}", token=token
    )
    if del_code not in {200, 204}:
        print(f"WARN: cleanup DELETE returned {del_code}: {del_data}", file=sys.stderr)
        return 1
    print(f"PASS: cleaned up smoke document {doc_id}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Live API + RAG smoke test.")
    parser.add_argument(
        "--base-url",
        default=os.getenv("LIVE_URL") or os.getenv("SMOKE_BASE_URL") or "http://localhost:8000",
        help="Target deployment base URL (defaults to LIVE_URL, SMOKE_BASE_URL, or localhost).",
    )
    parser.add_argument("--email", default=os.getenv("SMOKE_EMAIL", ""))
    parser.add_argument("--password", default=os.getenv("SMOKE_PASSWORD", ""))
    parser.add_argument("--timeout", type=int, default=90, help="Ingestion poll timeout in seconds.")
    args = parser.parse_args()
    return run_smoke_test(
        args.base_url,
        email=args.email or None,
        password=args.password or None,
        timeout_s=args.timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
