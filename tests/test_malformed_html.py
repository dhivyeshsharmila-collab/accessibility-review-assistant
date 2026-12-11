"""TEST 3 - MALFORMED HTML: parse safely, say it is malformed, analyse what is recoverable."""
from conftest import assert_valid_contract, types
from src.analyzer import review_html

MALFORMED = """<div class="card"><h2>Offers
<p>Great deals <span>today</div></p>
<img src="deal.png" alt="Deal banner>
<input type="text" name="q">
<ul><li>First<li>Second</ul>"""


def test_malformed_html_does_not_crash_and_is_flagged():
    report = review_html(MALFORMED)
    assert_valid_contract(report)
    assert report.status == "malformed_input"
    assert report.input_assessment.parse_problems, "parser problems should be listed"
    assert any("malformed" in u.lower() for u in report.uncertainties)


def test_malformed_html_recovers_content():
    report = review_html("<div><img src='a.png'><p>text<span></div></p><button></button>")
    assert report.status == "malformed_input"
    assert "Missing alt text" in types(report)
    assert "Button without accessible name" in types(report)


def test_unterminated_quote_is_repaired_and_later_content_still_analysed():
    report = review_html(MALFORMED)
    assert any("Unbalanced quote" in p and "<img>" in p for p in report.input_assessment.parse_problems)
    assert "Form input without associated label" in types(report)  # content after the broken tag survived
    flat = " ".join(MALFORMED.split())
    for issue in report.issues:  # evidence stays verbatim from what the user submitted
        assert " ".join(issue.evidence.rstrip("…").split()) in flat


def test_unclosed_and_stray_tags_are_described():
    report = review_html("<div><span>hello</div></p>")
    problems = " ".join(report.input_assessment.parse_problems)
    assert "<span>" in problems and "</p>" in problems


def test_garbage_inputs_never_crash():
    nasty = ["<<<<>>>>", "<", ">", "<a <b <c>", "<!-- never closed", "<div " * 500,
             "\x00\x01<img src=x>", "<div>" * 3000, "&#x0; &bogus; <p\n\n", "<![CDATA[ x ]]>", "</div></div></div>"]
    for text in nasty:
        report = review_html(text)
        assert_valid_contract(report)
        assert report.status in ("success", "incomplete_input", "malformed_input", "failed")
