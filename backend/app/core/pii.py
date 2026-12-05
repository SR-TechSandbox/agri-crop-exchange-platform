"""Zero-PII validation guardrails for free-text fields."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import AfterValidator

_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
    re.IGNORECASE,
)

# Matches +91 / 91 prefixed or standalone 10-digit Indian mobile numbers starting with 6-9.
_INDIAN_MOBILE_RE = re.compile(
    r"(?:\+91[\s\-]?|(?<!\d)91[\s\-]?)?(?<!\d)[6-9]\d{4}[\s\-]?\d{5}(?!\d)"
)

# Matches 12-digit Aadhaar-like sequences (contiguous or 4-4-4 separated by space/hyphen).
_AADHAAR_RE = re.compile(
    r"(?<!\d)\d{4}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)"
)


def detect_pii(text: str) -> str | None:
    """Return a description of the first PII pattern found, or None if clean."""
    if _EMAIL_RE.search(text):
        return "email address"
    if _AADHAAR_RE.search(text):
        return "12-digit Aadhaar-like number sequence"
    if _INDIAN_MOBILE_RE.search(text):
        return "Indian mobile number"
    return None


def validate_no_pii(value: str | None) -> str | None:
    """Pydantic validator rejecting free-text containing phone numbers, emails, or Aadhaar."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    detected = detect_pii(cleaned)
    if detected is not None:
        raise ValueError(
            f"PII is not permitted in free-text fields (detected {detected})."
        )
    return cleaned


NoPIIOptionalStr = Annotated[str | None, AfterValidator(validate_no_pii)]
