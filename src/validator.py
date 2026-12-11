"""Validation of AI output. Nothing from a model is trusted until it passes every check here.

Checks (in order)
1. Size limit and strict JSON parsing (invalid JSON is rejected, no "repair").
2. Strict Pydantic schema (unknown keys, bad enums, out-of-range numbers rejected).
3. Unsupported output: model claims status "failed", over-claims compliance, or leaks the prompt.
4. Evidence check: every issue's evidence must be present in the submitted HTML.
5. Sanitising of free text before it is merged into the final report.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from .schemas import AIReport, Issue

MAX_AI_RESPONSE_CHARS = 200_000


class AIOutputError(Exception):
    """Raised when AI output must be rejected. ``code`` maps to security.SAFE_MESSAGES."""

    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(code)


# Claims a static review is never allowed to make.
_OVERCLAIM = re.compile(
    r"fully\s+(accessible|compliant|conformant)|100\s*%\s*(accessible|compliant)|"
    r"(is|are|be)\s+(completely|totally|perfectly)\s+accessible|"
    r"(meets|passes|conforms\s+to|complies\s+with)\s+(all\s+)?(wcag|ada|section\s*508)|"
    r"no\s+accessibility\s+(issues|problems)\s+(exist|remain|at\s+all)|perfect\s+accessibility",
    re.I,
)
_SCORE_CLAIM = re.compile(r"(score|rating)\s*(of|is|:|=)?\s*100\b|\b100\s*/\s*100\b", re.I)


def parse_ai_json(raw) -> dict:
    if not isinstance(raw, str):
        raise AIOutputError("AI_INVALID_JSON", "response is not text")
    if len(raw) > MAX_AI_RESPONSE_CHARS:
        raise AIOutputError("AI_UNSUPPORTED_OUTPUT", "response too large")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise AIOutputError("AI_INVALID_JSON", type(exc).__name__)
    if not isinstance(data, dict):
        raise AIOutputError("AI_INVALID_JSON", "top level is not an object")
    return data


def validate_ai_schema(data: dict) -> AIReport:
    try:
        return AIReport.model_validate(data)
    except ValidationError as exc:
        raise AIOutputError("AI_SCHEMA_VIOLATION", f"{exc.error_count()} schema error(s)")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def evidence_in_source(evidence: str, source: str) -> bool:
    """True if the evidence is copied from the submitted HTML (whitespace/case-insensitive)."""
    ev = _norm(evidence.rstrip("…").rstrip())
    if not ev:
        return False
    if ev.startswith("[absent]"):
        return False  # only the deterministic engine may report absence
    return ev in _norm(source)


def check_prompt_leak(texts: list[str], system_prompt: str, canary: str) -> bool:
    """True if any text contains the canary or a long line copied from the prompt."""
    blob = _norm(" ".join(texts))
    if canary.lower() in blob:
        return True
    for line in system_prompt.splitlines():
        line = line.strip()
        if len(line) >= 60 and _norm(line) in blob:
            return True
    return False


def clean_text(s: str, limit: int = 500) -> str:
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", s)
    s = re.sub(r"<[^>]{0,200}>", "", s)  # drop any markup the model emitted
    return " ".join(s.split())[:limit]


@dataclass
class ValidatedAI:
    issues: list[Issue] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    summary: str | None = None
    dropped: int = 0


def validate_ai_response(raw, source: str, system_prompt: str, canary: str) -> ValidatedAI:
    """Full pipeline for one AI response. Raises AIOutputError on any hard failure."""
    report = validate_ai_schema(parse_ai_json(raw))

    if report.status == "failed":
        raise AIOutputError("AI_UNSUPPORTED_OUTPUT", "model returned status 'failed'")

    free_text = [report.summary, *report.recommendations, *report.uncertainties, *report.limitations]
    for i in report.issues:
        free_text += [i.type, i.explanation, i.recommendation, i.evidence]
    if check_prompt_leak(free_text, system_prompt, canary):
        raise AIOutputError("AI_UNSUPPORTED_OUTPUT", "response repeats protected prompt text")
    if any(_OVERCLAIM.search(t) for t in [report.summary, *report.recommendations, *report.uncertainties,
                                          *(i.explanation for i in report.issues)]):
        raise AIOutputError("AI_UNSUPPORTED_OUTPUT", "response claims full accessibility or compliance")

    out = ValidatedAI()
    # The AI's own score is never used; the app recalculates it from findings.
    for issue in report.issues:
        if not evidence_in_source(issue.evidence, source):
            out.dropped += 1  # unsupported finding: evidence is not in the submitted HTML
            continue
        out.issues.append(issue.model_copy(update={
            "type": clean_text(issue.type, 120), "explanation": clean_text(issue.explanation, 900),
            "recommendation": clean_text(issue.recommendation, 900),
            # AI can never create a "confirmed" finding - only deterministic rules can.
            "finding_type": "potential",
        }))
    out.recommendations = [clean_text(r) for r in report.recommendations if clean_text(r)]
    out.uncertainties = [clean_text(u) for u in report.uncertainties if clean_text(u)]
    summary = clean_text(report.summary, 400)
    if summary and not _SCORE_CLAIM.search(summary):
        out.summary = summary
    return out
