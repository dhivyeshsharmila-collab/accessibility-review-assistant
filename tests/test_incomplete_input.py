"""TEST 2 - INCOMPLETE INPUT: detect what is detectable, expose uncertainty, invent nothing."""
from conftest import assert_valid_contract, types
from src.analyzer import review_html

INCOMPLETE = '<div class="team">\n  <img src="team-photo.jpg">\n  <p>Meet our team and read more <a href="/about'


def test_incomplete_snippet_detects_missing_alt():
    report = review_html(INCOMPLETE)
    assert_valid_contract(report)
    assert "Missing alt text" in types(report)


def test_incomplete_snippet_has_explicit_status_and_uncertainty():
    report = review_html(INCOMPLETE)
    assert report.status == "incomplete_input"
    assert report.input_assessment.truncated is True
    assert any("cut off" in u for u in report.uncertainties)


def test_incomplete_snippet_does_not_invent_findings():
    report = review_html(INCOMPLETE)
    # no <html>/<title>: document-level problems must NOT be claimed, only flagged as unassessable
    assert "Missing document language" not in types(report)
    assert "Missing page title" not in types(report)
    assert any("page-level checks" in u for u in report.uncertainties)
    # the cut-off <a> tag was not analysed, so no link finding exists
    assert not any("Link" in t for t in types(report))


def test_every_evidence_string_comes_from_the_input():
    report = review_html(INCOMPLETE)
    flat = " ".join(INCOMPLETE.split())
    for issue in report.issues:
        assert " ".join(issue.evidence.rstrip("…").split()) in flat


def test_plain_text_is_reported_as_incomplete_not_crash():
    report = review_html("Just some words, no tags at all")
    assert report.status == "incomplete_input"
    assert report.issues == []
    assert any("no HTML elements" in u for u in report.uncertainties)
