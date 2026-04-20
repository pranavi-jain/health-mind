"""
bloodwork_parser.py — Extract structured biomarker data from a bloodwork PDF
by rendering each page as an image and sending it to Claude.
"""

import base64
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

import anthropic

MODEL = "claude-sonnet-4-20250514"

EXTRACTION_PROMPT = (
    "Extract all lab test parameters from this bloodwork report. "
    "Return ONLY a JSON array where each item has: "
    "marker_name, value, unit, reference_low, reference_high, test_date. "
    "If test_date not found on this page return null. "
    "If reference range not present return null for those fields. "
    "Do not include any prose, only the JSON array."
)


def _get_client() -> anthropic.Anthropic:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY is not set. Add it to .env: ANTHROPIC_API_KEY=sk-ant-..."
        )
    return anthropic.Anthropic(api_key=api_key)


def _pdf_to_images(pdf_bytes: bytes, dpi: int = 200) -> list[bytes]:
    """Render each PDF page to a PNG byte string. Returns a list of PNG bytes."""
    try:
        from pdf2image import convert_from_bytes
    except ImportError as exc:
        raise RuntimeError(
            "pdf2image is not installed. Run: pip install pdf2image pillow"
        ) from exc

    try:
        images = convert_from_bytes(pdf_bytes, dpi=dpi, fmt="png")
    except Exception as exc:
        raise RuntimeError(
            f"Could not render PDF pages. pdf2image requires poppler installed on your system. "
            f"On Windows: download poppler and add its /bin to PATH. Original error: {exc}"
        ) from exc

    out = []
    for img in images:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        out.append(buf.getvalue())
    return out


def _extract_page(client: anthropic.Anthropic, png_bytes: bytes) -> list[dict]:
    """Send a single page image to Claude and parse the returned JSON array."""
    b64 = base64.standard_b64encode(png_bytes).decode("utf-8")
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": EXTRACTION_PROMPT},
                ],
            }
        ],
    )
    text = response.content[0].text.strip()
    return _parse_json_array(text)


def _parse_json_array(text: str) -> list[dict]:
    """Parse a JSON array from Claude's response, tolerating code fences."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if not match:
            return []
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
    return data if isinstance(data, list) else []


def _normalize_date(val) -> str | None:
    """Accept YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY, etc. — return ISO format or None."""
    if not val or not isinstance(val, str):
        return None
    val = val.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(val, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _infer_date_from_filename(filename: str) -> str | None:
    """Pull a YYYY-MM-DD (or similar) from the filename if present."""
    if not filename:
        return None
    m = re.search(r"(\d{4})[-_]?(\d{2})[-_]?(\d{2})", filename)
    if m:
        y, mo, d = m.groups()
        try:
            return datetime(int(y), int(mo), int(d)).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def _coerce_float(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_bloodwork_pdf(pdf_bytes: bytes, filename: str = "") -> list[dict]:
    """
    Parse a bloodwork PDF and return biomarker rows ready for `insert_biomarkers`.

    Workflow:
      1. Render each page to PNG.
      2. Send each page to Claude for structured extraction.
      3. Merge, dedupe on (test_date, marker_name).
      4. Infer test_date from any row that has it, else filename, else today.
    """
    if not pdf_bytes:
        return []

    images = _pdf_to_images(pdf_bytes)
    if not images:
        return []

    client = _get_client()
    all_items: list[dict] = []
    for page_png in images:
        try:
            page_items = _extract_page(client, page_png)
            all_items.extend(page_items)
        except Exception:
            # Skip failed pages — other pages may still extract successfully
            continue

    # Determine report test_date
    dates = []
    for item in all_items:
        d = _normalize_date(item.get("test_date"))
        if d:
            dates.append(d)
    if dates:
        report_date = max(set(dates), key=dates.count)
    else:
        report_date = _infer_date_from_filename(filename) or datetime.today().strftime("%Y-%m-%d")

    # Normalize + dedupe
    seen = {}
    for item in all_items:
        name = (item.get("marker_name") or "").strip()
        if not name:
            continue
        value = _coerce_float(item.get("value"))
        if value is None:
            continue
        row = {
            "test_date": _normalize_date(item.get("test_date")) or report_date,
            "marker_name": name,
            "value": value,
            "unit": (item.get("unit") or "").strip() or None,
            "reference_low": _coerce_float(item.get("reference_low")),
            "reference_high": _coerce_float(item.get("reference_high")),
            "source_file": filename or None,
        }
        key = (row["test_date"], row["marker_name"].lower())
        seen[key] = row

    return list(seen.values())
