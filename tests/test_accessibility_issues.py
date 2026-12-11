"""TEST 5 - NORMAL ACCESSIBILITY ISSUES: detect, rate, explain, recommend, valid JSON."""
from conftest import assert_valid_contract, types
from src.analyzer import review_html

ISSUES_HTML = """<html>
<head><title>Sign up</title></head>
<body>
  <h1>Sign up</h1>
  <h4>Create your account</h4>
  <img src="banner.png">
  <input type="text" placeholder="Your name">
  <button></button>
</body>
</html>"""


def _by_type(report):
    return {i.type: i for i in report.issues}


def test_all_required_issues_are_detected():
    report = review_html(ISSUES_HTML)
    assert_valid_contract(report)
    found = types(report)
    for expected in ("Missing alt text", "Form input without associated label", "Button without accessible name",
                     "Missing document language", "Heading level skipped"):
        assert expected in found, f"{expected} not detected: {found}"
    assert "Missing page title" not in found  # title exists - no false positive


def test_severity_is_appropriate():
    issues = _by_type(review_html(ISSUES_HTML))
    assert issues["Missing alt text"].severity == "high"
    assert issues["Form input without associated label"].severity == "high"
    assert issues["Button without accessible name"].severity == "high"
    assert issues["Missing document language"].severity == "high"
    assert issues["Heading level skipped"].severity == "medium"
    assert all(i.finding_type == "confirmed" for i in issues.values())


def test_every_issue_has_explanation_recommendation_and_real_evidence():
    report = review_html(ISSUES_HTML)
    flat = " ".join(ISSUES_HTML.split())
    for i in report.issues:
        assert len(i.explanation) > 20 and len(i.recommendation) > 20
        assert " ".join(i.evidence.split()) in flat
        assert 0 < i.confidence <= 1


def test_score_is_calculated_from_findings_and_is_repeatable():
    first, second = review_html(ISSUES_HTML), review_html(ISSUES_HTML)
    # 4 confirmed high (15 each) + 1 confirmed medium (8) = 68 penalty
    assert first.overall_score == 100 - (4 * 15 + 8) == 32
    assert first.overall_score == second.overall_score
    assert first.to_json() == second.to_json()


def test_potential_issues_are_separated_from_confirmed():
    html = '<html lang="en"><head><title>T</title></head><body><h1>H</h1><div onclick="go()">Open</div></body></html>'
    report = review_html(html)
    potential = [i for i in report.potential if i.type == "Click handler on non-interactive element"]
    assert potential and potential[0].finding_type == "potential"
    assert any("potential" in u for u in report.uncertainties)
