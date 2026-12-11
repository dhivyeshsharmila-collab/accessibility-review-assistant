"""TEST 1 - VALID INPUT: best practices recognised, no false issues, valid JSON."""
from conftest import assert_valid_contract
from src.analyzer import review_html

VALID_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Contact Us - Example Lighting Co</title></head>
<body>
  <main>
    <h1>Contact us</h1>
    <img src="office.jpg" alt="Our office reception with a street lamp model on the desk">
    <h2>Send a message</h2>
    <form action="/send" method="post">
      <label for="name">Full name</label>
      <input type="text" id="name" name="name">
      <label for="email">Email address</label>
      <input type="email" id="email" name="email">
      <button type="submit">Send message</button>
    </form>
    <a href="/projects">View our street lighting projects</a>
  </main>
</body>
</html>"""


def test_valid_input_reports_no_false_issues():
    report = review_html(VALID_HTML)
    assert_valid_contract(report)
    assert report.status == "success"
    assert report.issues == [], [i.type for i in report.issues]
    assert report.overall_score == 100


def test_valid_input_identifies_best_practices():
    report = review_html(VALID_HTML)
    text = " ".join(report.best_practices_observed).lower()
    for expected in ("language", "title", "image", "form control", "button", "heading"):
        assert expected in text, f"best practice not recognised: {expected}"


def test_valid_input_still_states_limits():
    report = review_html(VALID_HTML)
    assert report.limitations, "a clean result must still list limitations"
    assert "not mean the page is accessible" in report.summary
