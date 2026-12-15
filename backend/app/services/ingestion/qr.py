"""Offline QR & barcode decoder, payload parser, URL safety inspector, and chunk builder."""

from __future__ import annotations

import io
import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from app.core.logging import get_logger
from app.services.ingestion.chunker import DocumentChunk
from app.services.rag.guardrails import strip_prompt_injection

logger = get_logger(__name__)

KNOWN_URL_SHORTENERS = frozenset(
    {
        "bit.ly",
        "tinyurl.com",
        "t.co",
        "goo.gl",
        "ow.ly",
        "is.gd",
        "buff.ly",
        "rebrand.ly",
        "cutt.ly",
        "shorturl.at",
        "rb.gy",
        "tiny.cc",
    }
)

_EMAIL_BODY_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_WIFI_FIELD_RE = re.compile(r"(T|S|P|H):([^;]*);")


@dataclass
class DecodedCode:
    """Decoded QR/barcode item with parsed metadata and URL safety notes."""

    raw_payload: str
    barcode_format: str
    payload_type: str
    parsed: dict[str, Any] = field(default_factory=dict)
    safety_notes: list[str] = field(default_factory=list)
    domain: str | None = None
    bbox: list[float] | None = None


def analyze_url_risk(url: str) -> tuple[str | None, list[str]]:
    """Inspect a URL string purely locally (NO network fetches) for phishing indicators."""
    notes: list[str] = []
    try:
        parsed = urlsplit(url.strip())
    except Exception:
        return None, ["Malformed URL syntax"]

    host = (parsed.hostname or "").strip().lower()
    scheme = (parsed.scheme or "").lower()
    if scheme == "http":
        notes.append("Unencrypted HTTP link (not HTTPS)")
    if not host:
        notes.append("URL missing hostname")
        return None, notes

    if host.startswith("xn--") or ".xn--" in host:
        notes.append("Contains punycode internationalized domain (verify spelling carefully)")

    try:
        ipaddress.ip_address(host.strip("[]"))
        notes.append("Points directly to a raw IP address rather than a domain name")
    except ValueError:
        pass

    if host in KNOWN_URL_SHORTENERS or any(host.endswith(f".{s}") for s in KNOWN_URL_SHORTENERS):
        notes.append(f"Uses URL shortener ({host}); final destination cannot be seen upfront")

    return host, notes


def classify_qr_payload(raw_text: str) -> tuple[str, dict[str, Any], str | None, list[str]]:
    """Classify and parse a QR/barcode payload purely offline without network calls."""
    text = (raw_text or "").strip()
    low = text.lower()
    notes: list[str] = []
    domain: str | None = None
    parsed: dict[str, Any] = {}

    if low.startswith(("http://", "https://")):
        domain, notes = analyze_url_risk(text)
        parsed = {"url": text, "domain": domain or ""}
        return "url", parsed, domain, notes

    if low.startswith("mailto:") or _EMAIL_BODY_RE.match(text):
        addr = text[7:].split("?")[0] if low.startswith("mailto:") else text
        return "email", {"email": addr}, None, []

    if low.startswith("tel:"):
        return "phone", {"phone": text[4:]}, None, []

    if text.upper().startswith("WIFI:"):
        fields = {m.group(1): m.group(2) for m in _WIFI_FIELD_RE.finditer(text[5:])}
        return (
            "wifi",
            {
                "ssid": fields.get("S", ""),
                "encryption": fields.get("T", "nopass"),
                "hidden": fields.get("H", "false"),
            },
            None,
            ["Contains wireless network configuration details"],
        )

    if "BEGIN:VCARD" in text.upper():
        vc: dict[str, str] = {}
        for ln in text.splitlines():
            if ":" in ln:
                k, _, v = ln.partition(":")
                key_name = k.split(";")[0].strip().upper()
                if key_name in {"FN", "N", "ORG", "TITLE", "TEL", "EMAIL", "URL"}:
                    vc[key_name.lower()] = v.strip()
        return "vcard", vc, None, []

    if low.startswith("geo:"):
        coords = text[4:].split("?")[0]
        return "geo", {"coordinates": coords}, None, []

    if low.startswith(("upi://", "bitcoin:", "ethereum:", "payto://")):
        scheme = low.split(":", 1)[0]
        notes.append("Payment URI: verify recipient details out-of-band before approving payment")
        return "payment_uri", {"scheme": scheme, "uri": text}, None, notes

    return "text", {"text": text}, None, []


def _extract_bbox(pos: Any, width: int, height: int) -> list[float] | None:
    if pos is None:
        return None
    pts = []
    for attr in ("top_left", "top_right", "bottom_right", "bottom_left"):
        p = getattr(pos, attr, None)
        if p is not None and hasattr(p, "x") and hasattr(p, "y"):
            pts.append((float(p.x), float(p.y)))
    if not pts:
        return None
    xs = [max(0.0, min(float(width), p[0])) for p in pts]
    ys = [max(0.0, min(float(height), p[1])) for p in pts]
    return [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]


def decode_barcodes_from_image_bytes(
    image_bytes: bytes,
    *,
    try_rotations: bool = True,
) -> list[DecodedCode]:
    """Decode all QR codes and common barcodes inside image bytes purely offline."""
    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as im:
        base_img = im.convert("RGB")
        orig_w, orig_h = base_img.size

    found: list[DecodedCode] = []
    seen_payloads: set[tuple[str, str]] = set()

    try:
        import zxingcpp
    except ImportError:
        zxingcpp = None  # type: ignore[assignment]

    if zxingcpp is not None:
        angles = (0, 90, 180, 270) if try_rotations else (0,)
        # Upscale small/low-contrast images automatically if 1x detects nothing
        scales = [1, 2]
        for scale in scales:
            for angle in angles:
                work = base_img
                if scale > 1:
                    work = work.resize(
                        (orig_w * scale, orig_h * scale),
                        Image.Resampling.BICUBIC,
                    )
                if angle != 0:
                    work = work.rotate(angle, expand=True)
                try:
                    results = zxingcpp.read_barcodes(work)
                except Exception as exc:
                    logger.debug("zxing_decode_error", error=str(exc))
                    results = []
                for item in results:
                    raw = (getattr(item, "text", None) or "").strip()
                    fmt = str(getattr(item, "format", "QRCode"))
                    if not raw or (raw, fmt) in seen_payloads:
                        continue
                    seen_payloads.add((raw, fmt))
                    clean_raw = strip_prompt_injection(raw)
                    ptype, parsed, domain, notes = classify_qr_payload(clean_raw)
                    bbox = None
                    if angle == 0 and scale == 1:
                        bbox = _extract_bbox(getattr(item, "position", None), orig_w, orig_h)
                    elif angle == 0 and scale > 1:
                        scaled_box = _extract_bbox(
                            getattr(item, "position", None), orig_w * scale, orig_h * scale
                        )
                        if scaled_box:
                            bbox = [round(v / scale, 1) for v in scaled_box]
                    found.append(
                        DecodedCode(
                            raw_payload=clean_raw,
                            barcode_format=fmt,
                            payload_type=ptype,
                            parsed=parsed,
                            safety_notes=notes,
                            domain=domain,
                            bbox=bbox,
                        )
                    )
            if found:
                break

    if not found:
        try:
            import cv2
            import numpy as np

            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            mat = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if mat is not None:
                det = cv2.QRCodeDetector()
                ok, vals, _, _ = det.detectAndDecodeMulti(mat)
                if ok and vals is not None:
                    for v in vals:
                        raw = (v or "").strip()
                        if raw and (raw, "QRCode") not in seen_payloads:
                            seen_payloads.add((raw, "QRCode"))
                            clean_raw = strip_prompt_injection(raw)
                            ptype, parsed, domain, notes = classify_qr_payload(clean_raw)
                            found.append(
                                DecodedCode(
                                    raw_payload=clean_raw,
                                    barcode_format="QRCode",
                                    payload_type=ptype,
                                    parsed=parsed,
                                    safety_notes=notes,
                                    domain=domain,
                                )
                            )
        except Exception:
            pass

    return found


def qr_codes_to_chunks(
    codes: list[DecodedCode],
    *,
    document_id: str,
    filename: str,
    page: int,
    department: str,
    visibility: str,
    allowed_roles: list[str],
    owner_id: str,
    start_chunk_index: int,
    image_key: str | None = None,
) -> list[DocumentChunk]:
    """Convert decoded QR/barcodes into structured, permission-scoped chunks."""
    chunks: list[DocumentChunk] = []
    for offset, code in enumerate(codes):
        meta_json = json.dumps(
            {
                "type": code.payload_type,
                "format": code.barcode_format,
                "domain": code.domain,
                "parsed": code.parsed,
                "safety_notes": code.safety_notes,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        notes_str = "; ".join(code.safety_notes) if code.safety_notes else "None"
        domain_line = f"Domain: {code.domain}\n" if code.domain else ""
        text = (
            f"[{filename} | p.{page} | QR/Barcode]\n"
            f"Decoded {code.barcode_format} ({code.payload_type}) payload:\n"
            f"Untrusted Payload: {code.raw_payload}\n"
            f"{domain_line}"
            f"Safety Notes: {notes_str}\n"
            f"Metadata JSON: {meta_json}"
        )
        chunks.append(
            DocumentChunk(
                document_id=document_id,
                filename=filename,
                page=page,
                section_title=f"QR Code p.{page}",
                chunk_index=start_chunk_index + offset,
                text=text,
                department=department,
                visibility=visibility,
                allowed_roles=allowed_roles,
                owner_id=owner_id,
                chunk_type="qr",
                source_type="qr",
                image_key=image_key,
                image_path=(
                    f"/api/v1/documents/{document_id}/pages/{page}/preview" if image_key else None
                ),
                caption=f"QR ({code.payload_type}): {code.raw_payload[:100]}",
                bbox=code.bbox,
            )
        )
    return chunks
