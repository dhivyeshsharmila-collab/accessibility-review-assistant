"""Extra tests: input validation, AI failure handling, fallback, schema strictness, logging."""
import http.server
import json
import threading
import time

import pytest
from pydantic import ValidationError

from conftest import assert_valid_contract, types
from src.ai_provider import (
    AIProvider, AIProviderError, AIProviderTimeout, MockAIProvider, OpenAICompatibleProvider, ProviderSettings, get_provider,
)
from src.analyzer import review_html
from src.schemas import AIReport, AccessibilityReport, Issue
from src.security import MAX_INPUT_CHARS

HTML = '<html lang="en"><head><title>T</title></head><body><h1>Hi</h1><img src="a.png"></body></html>'


class Raw(AIProvider):
    name, mode = "raw", "ai_assisted"

    def __init__(self, text=None, exc=None, delay=0):
        self.text, self.exc, self.delay = text, exc, delay

    def generate(self, system_prompt, user_message, timeout):
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.text


def good(evidence='<img src="a.png">', **over):
    issue = {"type": "Missing alt text", "severity": "high", "element": "img", "evidence": evidence,
             "explanation": "Image has no alt.", "recommendation": "Add alt.", "confidence": 0.9, "finding_type": "confirmed"}
    issue.update(over)
    return json.dumps({"status": "success", "overall_score": 80, "summary": "Needs work.", "issues": [issue],
                       "recommendations": ["Add alt."], "uncertainties": [], "limitations": ["Static only."]})


# ---- input validation -------------------------------------------------------
@pytest.mark.parametrize("bad,code", [("", "EMPTY_INPUT"), ("   \n\t ", "EMPTY_INPUT"), (None, "INVALID_INPUT_TYPE"),
                                      (123, "INVALID_INPUT_TYPE"), ("x" * (MAX_INPUT_CHARS + 1), "INPUT_TOO_LARGE")],
                         ids=["empty", "whitespace", "none", "number", "too_large"])
def test_bad_input_gives_failed_report(bad, code):
    r = review_html(bad)
    assert_valid_contract(r)
    assert r.status == "failed" and r.error.code == code and r.overall_score is None


# ---- AI failure modes all fall back ------------------------------------------
@pytest.mark.parametrize("provider,reason", [
    (Raw(exc=AIProviderTimeout("t")), "AI_TIMEOUT"),
    (Raw(exc=AIProviderError("down")), "AI_PROVIDER_ERROR"),
    (Raw(exc=RuntimeError("boom secret-key-123")), "AI_PROVIDER_ERROR"),
    (Raw(text="not json at all"), "AI_INVALID_JSON"),
    (Raw(text='```json\n{"status":"success"}\n```'), "AI_INVALID_JSON"),
    (Raw(text="[1,2,3]"), "AI_INVALID_JSON"),
    (Raw(text=json.dumps({"status": "success"})), "AI_SCHEMA_VIOLATION"),
    (Raw(text=good().replace('"high"', '"urgent"')), "AI_SCHEMA_VIOLATION"),
    (Raw(text=good().replace("0.9", "1.7")), "AI_SCHEMA_VIOLATION"),
    (Raw(text=good().replace('"overall_score": 80', '"overall_score": 140')), "AI_SCHEMA_VIOLATION"),
    (Raw(text=good().replace('"status": "success"', '"status": "failed"')), "AI_UNSUPPORTED_OUTPUT"),
    (Raw(text=json.dumps({**json.loads(good()), "extra_key": 1})), "AI_SCHEMA_VIOLATION"),
    (Raw(text=json.dumps({**json.loads(good()), "summary": "This page is fully accessible and WCAG compliant."})), "AI_UNSUPPORTED_OUTPUT"),
    (Raw(text=good(), delay=3), "AI_TIMEOUT"),
])
def test_ai_failure_falls_back_to_local_engine(provider, reason):
    r = review_html(HTML, provider=provider, timeout=1)
    assert_valid_contract(r)
    assert r.analysis_mode == "fallback_local_rule_engine"
    assert r.fallback_reason == reason
    assert "Missing alt text" in types(r)  # deterministic result still delivered
    assert "secret-key-123" not in r.to_json()  # raw exception text never leaks


def test_valid_ai_answer_is_accepted_and_ai_cannot_create_confirmed_findings():
    extra = good(evidence="<h1>Hi</h1>", type="Vague heading", element="h1", severity="low")
    r = review_html(HTML, provider=Raw(text=extra))
    assert r.analysis_mode == "ai_assisted"
    vague = next(i for i in r.issues if i.type == "Vague heading")
    assert vague.finding_type == "potential"


def test_ai_finding_with_invented_evidence_is_dropped():
    r = review_html(HTML, provider=Raw(text=good(evidence='<video src="never-in-input.mp4">', type="Invented", element="video")))
    assert "Invented" not in types(r)
    assert any("discarded" in u for u in r.uncertainties)


def test_mock_provider_runs_whole_pipeline():
    r = review_html(HTML, provider=MockAIProvider())
    assert r.analysis_mode == "local_mock_ai" and r.fallback_reason is None
    assert types(r).count("Missing alt text") == 1  # AI duplicate is merged


# ---- real HTTP provider tested against a local stub server -------------------
def _serve(handler_fn):
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            handler_fn(self)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _provider(srv, timeout=2.0):
    return OpenAICompatibleProvider(ProviderSettings("openai_compatible", f"http://127.0.0.1:{srv.server_port}/v1", "stub-model", timeout))


def test_openai_compatible_provider_success_against_stub(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-key")
    seen = {}

    def ok(h):
        body = json.loads(h.rfile.read(int(h.headers["Content-Length"])))
        seen["auth"], seen["body"] = h.headers.get("Authorization"), body
        out = json.dumps({"choices": [{"message": {"content": good()}}]}).encode()
        h.send_response(200); h.send_header("Content-Length", str(len(out))); h.end_headers(); h.wfile.write(out)

    srv = _serve(ok)
    r = review_html(HTML, provider=_provider(srv))
    srv.shutdown()
    assert r.analysis_mode == "ai_assisted"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["messages"][0]["role"] == "system" and seen["body"]["messages"][1]["role"] == "user"
    assert "BEGIN_UNTRUSTED_HTML" in seen["body"]["messages"][1]["content"]
    assert "BEGIN_UNTRUSTED_HTML" not in seen["body"]["messages"][0]["content"].split("OUTPUT FORMAT")[0].split("# TRUST")[0]
    assert seen["body"]["temperature"] == 0.0


def test_openai_compatible_provider_http_error_and_timeout_fall_back():
    def err(h):
        h.send_response(500); h.end_headers()

    def slow(h):
        time.sleep(3)

    for fn, reason in ((err, "AI_PROVIDER_ERROR"), (slow, "AI_TIMEOUT")):
        srv = _serve(fn)
        r = review_html(HTML, provider=_provider(srv, 1.0), timeout=1.0)
        srv.shutdown()
        assert r.analysis_mode == "fallback_local_rule_engine" and r.fallback_reason == reason


def test_provider_without_configuration_falls_back():
    r = review_html(HTML, provider=OpenAICompatibleProvider(ProviderSettings("openai_compatible")))
    assert r.fallback_reason == "AI_NOT_CONFIGURED"


def test_get_provider_selection_and_no_hardcoded_key(monkeypatch):
    assert get_provider(ProviderSettings("none")) is None
    assert isinstance(get_provider(ProviderSettings("mock")), MockAIProvider)
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent
    for p in [*root.glob("src/*.py"), root / "app.py"]:
        text = p.read_text()
        assert not re.search(r"sk-[A-Za-z0-9]{10,}|api[_-]?key\s*=\s*[\"'][^\"']+[\"']", text, re.I), f"possible hardcoded key in {p}"


# ---- schema strictness --------------------------------------------------------
def test_schema_rejects_bad_values():
    base = dict(type="t", severity="low", element="img", evidence="e", explanation="x", recommendation="y", confidence=0.5)
    Issue(**base)
    for bad in ({"severity": "urgent"}, {"confidence": 1.01}, {"confidence": -0.1}, {"confidence": True}, {"extra": 1}, {"type": ""}):
        with pytest.raises(ValidationError):
            Issue(**{**base, **bad})
    with pytest.raises(ValidationError):
        AIReport(status="success", overall_score=101, summary="s", issues=[], recommendations=[], uncertainties=[], limitations=[])
    with pytest.raises(ValidationError):
        AIReport(status="great", overall_score=1, summary="s", issues=[], recommendations=[], uncertainties=[], limitations=[])
    with pytest.raises(ValidationError):
        AccessibilityReport(status="failed", summary="s")  # failed requires error info


def test_empty_issue_list_is_valid():
    r = AccessibilityReport(status="success", overall_score=100, summary="ok")
    assert r.issues == []


# ---- logging never stores submitted HTML --------------------------------------
def test_logs_do_not_contain_submitted_html(caplog):
    secret = "SUPER-SECRET-TEXT-12345"
    with caplog.at_level("INFO", logger="accessibility_review"):
        review_html(f"<div>{secret}</div><img src=a.png>")
        review_html(f"<div>{secret}</div><<<")
    assert secret not in caplog.text
    assert "review_done" in caplog.text


def test_all_ui_examples_run():
    from src.examples import EXAMPLES
    for name, html in EXAMPLES.items():
        assert_valid_contract(review_html(html)), name
