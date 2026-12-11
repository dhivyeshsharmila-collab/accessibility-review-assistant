import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.schemas import AccessibilityReport  # noqa: E402

CORE_KEYS = {"status", "overall_score", "summary", "issues", "recommendations", "uncertainties", "limitations"}
ISSUE_KEYS = {"type", "severity", "element", "evidence", "explanation", "recommendation", "confidence", "finding_type"}


def assert_valid_contract(report: AccessibilityReport):
    """The report must survive a JSON round trip through the strict schema."""
    data = json.loads(report.to_json())
    assert CORE_KEYS <= set(data), "contract keys missing"
    for issue in data["issues"]:
        assert ISSUE_KEYS == set(issue)
        assert 0 <= issue["confidence"] <= 1
    again = AccessibilityReport.model_validate_json(report.to_json())
    assert again == report
    return data


def types(report):
    return [i.type for i in report.issues]
