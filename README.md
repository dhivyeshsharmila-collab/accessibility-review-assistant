# Generative AI – Accessibility Review Assistant (GAI-023)

A standalone tool that reviews a pasted HTML snippet for common web accessibility problems, explains each one in plain English, and suggests a fix. It works **offline with no API key** (deterministic rule engine) and has a modular AI layer that can be switched on later. Submitted HTML is treated as **untrusted data**: it is parsed, never rendered or executed.

> Simulated assessment project. No real company integration. Static HTML analysis cannot find every accessibility problem and this tool does not certify WCAG compliance.

## Features

- Streamlit UI: HTML input, **Analyze HTML**, **Clear input**, five example snippets, loading spinner, error messages
- Detects: missing `alt`, unlabelled form controls, buttons/links with no accessible name, missing `lang`, missing `<title>`, heading-order problems, empty interactive elements, frames/graphics without names, plus manual-review hints (click handlers on non-interactive elements, positive `tabindex`, media captions, inline colours, duplicate ids, …)
- Every finding has: type, element, severity, explanation, recommendation, confidence, evidence copied from your HTML, and a `confirmed` / `potential` label
- Score calculated by code from the findings (never by the AI)
- Versioned prompt `accessibility-review-v1.0` (`prompts/accessibility_review_v1.txt`)
- Strict Pydantic output contract; invalid / unsafe AI output is rejected and the local engine is used instead (the report says which mode ran)
- Prompt-injection defence: instructions and HTML in separate messages, random-marker fencing, schema + evidence + leak/over-claim checks, deterministic findings the AI cannot remove

## Quick start

```bash
git clone <your-repo-url> accessibility-review-assistant
cd accessibility-review-assistant

python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

streamlit run app.py                 # opens http://localhost:8501
pytest -v                            # run all tests
```

## AI provider (optional)

The app needs **no key**. The sidebar offers three modes:

| Mode | What it does |
|---|---|
| Local rule engine | Deterministic BeautifulSoup rules (default) |
| Mock AI pipeline | Offline stand-in "model" that goes through the full prompt → JSON → validation → merge path |
| OpenAI-compatible API | Any server with `POST {AI_BASE_URL}/chat/completions` (hosted or a local model server) |

Configure with environment variables (see `.env.example`); keys are never stored in code:

```bash
export AI_PROVIDER=openai_compatible
export AI_BASE_URL=https://your-provider/v1
export AI_MODEL=your-model-name
export AI_API_KEY=...                # never commit this
streamlit run app.py
```

On Streamlit Cloud put the same names in `.streamlit/secrets.toml` / the Secrets panel (that file is git-ignored). If the provider times out, errors, returns invalid JSON, breaks the schema, leaks the prompt or over-claims compliance, the report falls back to the local engine and shows `analysis_mode: fallback_local_rule_engine` with a `fallback_reason`.

## Project structure

```
app.py                      Streamlit UI
prompts/accessibility_review_v1.txt   versioned system prompt
src/schemas.py              Pydantic contract (AIReport, AccessibilityReport, Issue)
src/security.py             input validation, injection markers, safe logging
src/html_parser.py          safe parsing, malformed/truncated detection, verbatim evidence
src/fallback_engine.py      deterministic accessibility rules + score
src/ai_provider.py          provider interface, mock provider, OpenAI-compatible provider
src/validator.py            strict JSON/schema/evidence/leak checks for AI output
src/analyzer.py             orchestration + fallback
tests/                      5 mandatory test files + test_robustness.py
docs/                       implementation_notes.md, architecture.md, limitations.md, test_results.txt
presentation/               PowerPoint + build script
screenshots/                real screenshots of the running app
```

## Example

Input:

```html
<html>
<head><title>Sign up</title></head>
<body>
  <h1>Sign up</h1>
  <h4>Create your account</h4>
  <img src="banner.png">
  <input type="text" placeholder="Your name">
  <button></button>
</body>
</html>
```

Output (abridged; produced by the app, 2 of 5 issues shown):

```json
{
  "status": "success",
  "overall_score": 32,
  "summary": "Found 5 confirmed issue(s) and 0 potential issue(s) needing manual review. Highest severity: high. Accessibility improvements are required.",
  "issues": [
    {
      "type": "Missing alt text",
      "severity": "high",
      "element": "img",
      "evidence": "<img src=\"banner.png\">",
      "explanation": "The image has no alt attribute, so screen readers may read the file name or skip the image.",
      "recommendation": "Add a meaningful alt attribute describing the image, or alt=\"\" if the image is purely decorative.",
      "confidence": 0.98,
      "finding_type": "confirmed"
    },
    {
      "type": "Form input without associated label",
      "severity": "high",
      "element": "input",
      "evidence": "<input type=\"text\" placeholder=\"Your name\">",
      "explanation": "The form control has no associated <label>, ... A placeholder is not a substitute for a label.",
      "recommendation": "Add a <label for=\"...\"> that matches the control's id, ...",
      "confidence": 0.95,
      "finding_type": "confirmed"
    }
  ],
  "recommendations": ["Add a meaningful alt attribute ...", "..."],
  "uncertainties": [],
  "limitations": ["Static HTML analysis cannot verify actual keyboard usability or focus order.", "..."],
  "prompt_version": "accessibility-review-v1.0",
  "analysis_mode": "local_rule_engine"
}
```

Score method: `100 − penalties` (confirmed: critical 25 / high 15 / medium 8 / low 3; potential findings count 25 %, minimum 1). Here: 4 × 15 + 8 = 68 → 32.

## Tests

`pytest -v` runs 56 tests: the five mandatory assessment tests (26 test functions across `test_valid_input.py`, `test_incomplete_input.py`, `test_malformed_html.py`, `test_prompt_injection.py`, `test_accessibility_issues.py`) plus `test_robustness.py` (input validation, AI failure fallbacks, HTTP provider against a local stub server, schema strictness, logging). The real run is recorded in `docs/test_results.txt`.

## Security summary and remaining risks

Implemented: input validation and size limit, HTML never rendered/executed (UI shows it only in `st.code` / `st.text`), delimited untrusted-data prompt, strict schema, evidence verification, prompt-leak canary, over-claim filter, safe error messages, logs without submitted HTML, keys only from environment.

Not claimed: the app is **not** "completely secure". A real model could still be misled in ways the checks cannot detect (for example a plausible but wrong *potential* finding with genuine evidence); deterministic findings and the code-computed score limit the damage. See `docs/limitations.md`.

## Documentation

`docs/implementation_notes.md` (full write-up) · `docs/architecture.md` · `docs/limitations.md` · `presentation/accessibility_review_assistant.pptx`
# accessibility-review-assistant
