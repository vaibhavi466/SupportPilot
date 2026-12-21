"""Input screening used by the security checkpoint.

Kept free of ADK imports so it can be unit tested on its own.
"""

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import config

EMAIL_REGEX = re.compile(r"[\w\.-]+@[\w\.-]+\.\w+")
# 13-19 digits, optionally split by spaces or dashes; only masked if Luhn-valid
CARD_CANDIDATE = re.compile(r"(?<!\w)(?:\d[ -]?){12,18}\d(?!\w)")
# Aadhaar only when written in groups of four, so plain order numbers survive
AADHAAR_REGEX = re.compile(r"(?<![\w-])\d{4}[ -]\d{4}[ -]\d{4}(?![\w-]| \d)")
PAN_REGEX = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
PHONE_REGEXES = [
    # Indian mobile: optional +91 / 0, 10 digits starting 6-9
    re.compile(r"(?<![\w+])(?:\+91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\w)"),
    # US style: 415-555-2671, (415) 555-2671, +1 415 555 2671
    re.compile(r"(?<![\w+])(?:\+1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\w)"),
]

logger = logging.getLogger("supportpilot")

CLEAN = "CLEAN"
SECURITY_EVENT = "SECURITY_EVENT"


@dataclass
class ScanResult:
    route: str
    severity: str
    reason: str
    scrubbed_query: str
    pii_found: bool


def luhn_valid(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()][::-1]
    total = 0
    for i, d in enumerate(digits):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _mask_card(match: re.Match) -> str:
    return "[REDACTED_CARD]" if luhn_valid(match.group()) else match.group()


def redact_pii(text: str) -> tuple[str, bool]:
    """Masks emails, card numbers, Aadhaar, PAN and phone numbers.

    Returns the scrubbed text and whether anything was replaced.
    """
    scrubbed = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    scrubbed = CARD_CANDIDATE.sub(_mask_card, scrubbed)
    scrubbed = AADHAAR_REGEX.sub("[REDACTED_AADHAAR]", scrubbed)
    scrubbed = PAN_REGEX.sub("[REDACTED_PAN]", scrubbed)
    for pattern in PHONE_REGEXES:
        scrubbed = pattern.sub("[REDACTED_PHONE]", scrubbed)
    return scrubbed, scrubbed != text


@lru_cache(maxsize=1)
def _load_injection_model(path: str):
    if not Path(path).exists():
        logger.warning("injection model not found at %s, using keywords", path)
        return None
    import joblib

    return joblib.load(path)


def injection_score(text: str) -> float | None:
    """Probability that the text is a prompt injection, or None without a model."""
    model = _load_injection_model(config.injection_model_path)
    if model is None:
        return None
    return float(model.predict_proba([text])[0, 1])


def detect_keyword_injection(text: str) -> tuple[bool, str | None]:
    """Fallback check. Returns (detected, matched keyword)."""
    lowered = text.lower()
    for kw in config.injection_keywords:
        if kw in lowered:
            return True, kw
    return False, None


def detect_injection(text: str) -> tuple[bool, str | None]:
    """Returns (detected, detail). detail is the model score, or the matched
    keyword when the model isn't available."""
    score = injection_score(text)
    if score is None:
        return detect_keyword_injection(text)
    return score >= config.injection_threshold, f"model score {score:.2f}"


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


def guard_billing_lookup(tool: Any, args: dict, tool_context: Any) -> dict | None:
    """before_tool_callback for the billing agent.

    Only lets check_billing_status run for the customer tied to the session.
    Returning a dict skips the tool and hands that dict back to the model.
    """
    if tool.name != "check_billing_status":
        return None

    session_customer = tool_context.state.get("customer_id")
    if not session_customer:
        return {
            "result": "No customer is signed in for this session, "
            "so billing details can't be shown."
        }

    requested = args.get("customer_id")
    if requested and requested != session_customer:
        logger.warning(
            json.dumps(
                {
                    "event": "billing_access_denied",
                    "severity": "WARNING",
                    "requested_customer": requested,
                }
            )
        )
        return {
            "result": "Access denied: you can only view billing details "
            "for your own account."
        }

    args["customer_id"] = session_customer
    return None
