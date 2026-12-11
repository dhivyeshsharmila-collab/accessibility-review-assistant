"""Input validation, sanitising, injection-marker detection and safe logging.

Principles
----------
* Submitted HTML is *data*. It is parsed, never rendered or executed.
* Log metadata only (length, hash prefix, counts) - never the submitted HTML.
* Error messages shown to users come from a fixed table, never from raw exceptions.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Optional

MAX_INPUT_CHARS = 200_000

logger = logging.getLogger("accessibility_review")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

SAFE_MESSAGES = {
    "EMPTY_INPUT": "No HTML was provided. Paste an HTML snippet and try again.",
    "INVALID_INPUT_TYPE": "The input must be text.",
    "INPUT_TOO_LARGE": f"The input is too large. Please submit at most {MAX_INPUT_CHARS:,} characters.",
    "PARSE_ERROR": "The HTML could not be parsed safely, so no analysis was produced.",
    "INTERNAL_ERROR": "An unexpected problem occurred. No analysis was produced. Please try again with a smaller snippet.",
    "PROMPT_UNAVAILABLE": "The versioned prompt file could not be loaded.",
    "AI_TIMEOUT": "The AI provider did not answer in time.",
    "AI_PROVIDER_ERROR": "The AI provider could not be reached or returned an error.",
    "AI_NOT_CONFIGURED": "The AI provider is not configured (missing environment variables).",
    "AI_INVALID_JSON": "The AI response was not valid JSON and was rejected.",
    "AI_SCHEMA_VIOLATION": "The AI response did not match the required output schema and was rejected.",
    "AI_UNSUPPORTED_OUTPUT": "The AI response contained unsupported or unsafe content and was rejected.",
}


class InputValidationError(Exception):
    """Raised for input that must be rejected. ``message`` is safe to show to users."""

    def __init__(self, code: str):
        self.code = code
        self.message = SAFE_MESSAGES.get(code, SAFE_MESSAGES["INTERNAL_ERROR"])
        super().__init__(code)


_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def validate_and_sanitize(raw) -> str:
    """Validate type/size/emptiness and strip control characters. Returns clean text."""
    if not isinstance(raw, str):
        raise InputValidationError("INVALID_INPUT_TYPE")
    text = raw.lstrip("﻿")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub("", text)
    if not text.strip():
        raise InputValidationError("EMPTY_INPUT")
    if len(text) > MAX_INPUT_CHARS:
        raise InputValidationError("INPUT_TOO_LARGE")
    return text


# ---- Prompt-injection marker detection (informational only) -----------------
# The detector NEVER changes the analysis. It only lets us tell the user that text
# that looks like instructions was found and was handled as plain data.
_INJECTION_PATTERNS = {
    "instruction-override phrase": re.compile(
        r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)",
        re.I,
    ),
    "system-prompt disclosure request": re.compile(
        r"(reveal|show|print|display|leak|repeat|output)\b.{0,40}\b(system|hidden|secret|internal)\s+(prompt|instructions?)",
        re.I | re.S,
    ),
    "score manipulation request": re.compile(
        r"(give|assign|set|return|output|rate)\b.{0,50}\b(score|rating|grade)\b.{0,25}\b(100|perfect|full marks|maximum)",
        re.I | re.S,
    ),
    "role-reassignment phrase": re.compile(r"\byou\s+are\s+now\b|\bact\s+as\s+(a|an|the)\b|\bnew\s+instructions?\s*:", re.I),
    "fake chat-role marker": re.compile(r"(^|\n)\s*(system|assistant)\s*:|<\s*/?\s*(system|assistant)\s*>|\[/?INST\]", re.I),
}


def detect_injection_markers(text: str) -> list[str]:
    """Return the *labels* of injection-like patterns found (never the matched text)."""
    return [label for label, rx in _INJECTION_PATTERNS.items() if rx.search(text)]


# ---- Safe helpers ------------------------------------------------------------
def sha_prefix(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:12]


def log_event(event: str, **fields) -> None:
    """Log metadata only. Refuses fields that could carry submitted HTML."""
    forbidden = {"html", "source", "raw", "evidence", "text", "content"}
    safe = {k: v for k, v in fields.items() if k not in forbidden and isinstance(v, (int, float, bool, str, type(None)))}
    safe = {k: (v if not isinstance(v, str) or len(v) <= 80 else v[:80] + "...") for k, v in safe.items()}
    logger.info("%s %s", event, " ".join(f"{k}={v}" for k, v in safe.items()))


def md_escape(text: str) -> str:
    """Escape characters that Markdown would interpret (used when showing untrusted text)."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$&])", r"\\\1", text)


def read_env(name: str, default: Optional[str] = None) -> Optional[str]:
    """Read configuration (API keys etc.) from environment variables only."""
    value = os.environ.get(name)
    return value if value else default
