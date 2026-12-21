"""Input screening used by the security checkpoint.

Kept free of ADK imports so it can be unit tested on its own.
"""

import re
from dataclasses import dataclass

from app.config import config

EMAIL_REGEX = re.compile(r"[\w\.-]+@[\w\.-]+\.\w+")
PHONE_REGEX = re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b")
CARD_REGEX = re.compile(r"\b(?:\d[ -]*?){13,16}\b")

CLEAN = "CLEAN"
SECURITY_EVENT = "SECURITY_EVENT"


@dataclass
class ScanResult:
    route: str
    severity: str
    reason: str
    scrubbed_query: str
    pii_found: bool


def redact_pii(text: str) -> tuple[str, bool]:
    """Masks emails, phone numbers and card numbers.

    Returns the scrubbed text and whether anything was replaced.
    """
    scrubbed = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    scrubbed = PHONE_REGEX.sub("[REDACTED_PHONE]", scrubbed)
    scrubbed = CARD_REGEX.sub("[REDACTED_CARD]", scrubbed)
    return scrubbed, scrubbed != text


def detect_injection(text: str) -> tuple[bool, str | None]:
    """Keyword check for prompt injection. Returns (detected, matched keyword)."""
    lowered = text.lower()
    for kw in config.injection_keywords:
        if kw in lowered:
            return True, kw
    return False, None


def is_too_long(text: str) -> bool:
    return len(text) > config.max_query_length


def scan(query: str) -> ScanResult:
    """Runs all checks and decides where the request should go."""
    scrubbed, pii_found = query, False
    if config.pii_redaction_enabled:
        scrubbed, pii_found = redact_pii(query)

    injection = False
    if config.injection_detection_enabled:
        injection, _ = detect_injection(query)

    if injection:
        return ScanResult(
            SECURITY_EVENT,
            "CRITICAL",
            "Potential prompt injection detected.",
            scrubbed,
            pii_found,
        )
    if is_too_long(query):
        return ScanResult(
            SECURITY_EVENT,
            "WARNING",
            f"Payload exceeds maximum allowed length of "
            f"{config.max_query_length} characters.",
            scrubbed,
            pii_found,
        )
    return ScanResult(CLEAN, "INFO", "Input approved.", scrubbed, pii_found)
