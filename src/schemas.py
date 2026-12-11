"""Structured output contract (Pydantic v2).

Two models matter:

* ``AIReport``          - the strict 7-field contract an AI provider must return.
* ``AccessibilityReport`` - the final report shown to the user / exported as JSON.
                           It is the contract plus metadata (mode, prompt version, ...).

Every model forbids unknown fields, so unexpected keys in model output are rejected.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PROMPT_VERSION = "accessibility-review-v1.0"
SCHEMA_VERSION = "1.0"

# ---- Allowed values ---------------------------------------------------------
Status = Literal["success", "incomplete_input", "malformed_input", "failed"]
Severity = Literal["low", "medium", "high", "critical"]
FindingType = Literal["confirmed", "potential"]
AnalysisMode = Literal[
    "local_rule_engine",  # no AI configured: deterministic engine only
    "local_mock_ai",  # offline mock "model" (wraps the engine) went through the AI pipeline
    "ai_assisted",  # a real AI provider answered and passed validation
    "fallback_local_rule_engine",  # AI was requested but failed -> deterministic engine used
    "none",  # analysis could not start (e.g. empty input)
]
InputKind = Literal["document", "fragment", "plain_text", "unknown"]

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _reject_bool(v):
    if isinstance(v, bool):
        raise ValueError("boolean is not a valid number")
    return v


class Issue(StrictModel):
    """One accessibility finding."""

    type: str = Field(min_length=1, max_length=120)
    severity: Severity
    element: str = Field(min_length=1, max_length=60)
    evidence: str = Field(min_length=1, max_length=600)
    explanation: str = Field(min_length=1, max_length=900)
    recommendation: str = Field(min_length=1, max_length=900)
    confidence: float = Field(ge=0.0, le=1.0)
    # "confirmed" = directly observable in the HTML; "potential" = needs manual/browser testing.
    finding_type: FindingType = "potential"

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf_not_bool(cls, v):
        return _reject_bool(v)


class AIReport(StrictModel):
    """The exact contract an AI provider must return (and nothing more)."""

    status: Status
    overall_score: int = Field(ge=0, le=100)
    summary: str = Field(min_length=1, max_length=600)
    issues: list[Issue] = Field(max_length=100)
    recommendations: list[str] = Field(max_length=50)
    uncertainties: list[str] = Field(max_length=50)
    limitations: list[str] = Field(max_length=50)

    @field_validator("overall_score", mode="before")
    @classmethod
    def _score_not_bool(cls, v):
        return _reject_bool(v)

    @field_validator("recommendations", "uncertainties", "limitations")
    @classmethod
    def _items_ok(cls, items: list[str]):
        for item in items:
            if not isinstance(item, str) or not item.strip() or len(item) > 500:
                raise ValueError("list items must be non-empty strings of at most 500 characters")
        return items


class ErrorInfo(StrictModel):
    code: str = Field(min_length=1, max_length=60)
    message: str = Field(min_length=1, max_length=400)


class InputAssessment(StrictModel):
    kind: InputKind = "unknown"
    char_count: int = Field(default=0, ge=0)
    truncated: bool = False
    parse_problems: list[str] = Field(default_factory=list, max_length=20)


class AccessibilityReport(StrictModel):
    """Final report. Core contract fields come first, metadata after."""

    status: Status
    overall_score: Optional[int] = Field(default=None, ge=0, le=100)
    summary: str = Field(min_length=1, max_length=600)
    issues: list[Issue] = Field(default_factory=list, max_length=200)
    recommendations: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    # ---- metadata ----
    schema_version: str = SCHEMA_VERSION
    prompt_version: str = PROMPT_VERSION
    analysis_mode: AnalysisMode = "local_rule_engine"
    fallback_reason: Optional[str] = None
    score_method: str = ""
    best_practices_observed: list[str] = Field(default_factory=list)
    security_notes: list[str] = Field(default_factory=list)
    input_assessment: InputAssessment = Field(default_factory=InputAssessment)
    error: Optional[ErrorInfo] = None

    @model_validator(mode="after")
    def _consistency(self):
        if self.status == "failed":
            if self.error is None:
                raise ValueError("a failed report must include error information")
            if self.overall_score is not None:
                raise ValueError("a failed report must not carry a score")
        else:
            if self.overall_score is None:
                raise ValueError("a non-failed report must include overall_score")
            if self.error is not None:
                raise ValueError("a non-failed report must not include error information")
        return self

    # convenience -----------------------------------------------------------
    @property
    def confirmed(self) -> list[Issue]:
        return [i for i in self.issues if i.finding_type == "confirmed"]

    @property
    def potential(self) -> list[Issue]:
        return [i for i in self.issues if i.finding_type == "potential"]

    def to_json(self, indent: int = 2) -> str:
        return self.model_dump_json(indent=indent)
