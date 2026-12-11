# Implementation Notes – Generative AI Accessibility Review Assistant (GAI-023)

## 1. Project introduction
This project is a small web application that reviews a pasted HTML snippet for common accessibility problems. It explains each problem in simple English, recommends a fix and returns a structured JSON report. It is a simulated, individual assignment: no real company system is connected.

## 2. Problem statement
Many web pages ship with accessibility barriers: images without alternative text, form fields without labels, empty buttons, missing page language. Checking by hand is slow. A language model can explain issues well but is unreliable on its own: it may invent findings, give arbitrary scores, or be manipulated by text hidden in the page it is reviewing. The problem is to build a reviewer that is useful *and* safe to trust.

## 3. Project objectives
1. Analyse supplied HTML for common accessibility issues (ten categories required).
2. Provide a form-based UI (Streamlit).
3. Use a versioned prompt (`accessibility-review-v1.0`) and a strict structured output contract.
4. Keep instructions and source data separate; defend against prompt injection.
5. Validate every generated output; expose uncertainty instead of inventing facts.
6. Work without a paid API key, with explicit failure handling and a deterministic fallback.
7. Prove behaviour with five assessment tests run in pytest.

## 4. Technology stack
Python 3 · Streamlit (UI) · BeautifulSoup4 with `html.parser` (parsing) · Pydantic v2 (schema validation) · JSON (reports) · Pytest (tests) · Git/GitHub (version control). AI: modular provider interface with an offline mock and an OpenAI-compatible HTTP provider (standard library `urllib`). Environment used for the recorded run: Python 3.13, Streamlit 1.68, pydantic 2.13, beautifulsoup4 4.15, pytest 9.1.

## 5. System architecture
See `docs/architecture.md`. In short: UI → `analyzer.review_html` → security checks → parser → deterministic rule engine → optional AI provider → validator → merge → code-computed score → Pydantic report.

## 6. Application workflow
1. User pastes HTML (or loads an example) and presses **Analyze HTML**.
2. Input is validated (type, empty, ≤ 200,000 characters), control characters are removed.
3. The parser builds a tree, detects truncation and structural problems, and repairs unterminated quotes so later content is still analysed.
4. The rule engine produces findings with verbatim evidence.
5. If an AI mode is selected, the prompt and fenced HTML are sent; the response is validated and merged. Any failure falls back to step 4's result.
6. The score is computed from findings; the report is validated against the schema and shown (issues, recommendations, good practices, uncertainty, JSON).

## 7. Prompt engineering approach
The prompt gives the model one narrow job (review only the supplied HTML), a plain-English style, and strict rules: never invent facts, put unknowns in `uncertainties`, cite exact evidence, give a confidence, never claim full compliance, and return only JSON. It also tells the model when to use `potential` versus `confirmed`, and what to return when it cannot finish (`incomplete_input`, never `failed`).

## 8. Versioned prompt design
`prompts/accessibility_review_v1.txt` starts with `PROMPT_VERSION: accessibility-review-v1.0`. The loader checks that line against `PROMPT_VERSION` in `src/schemas.py`; a mismatch or missing file is a controlled failure (`PROMPT_UNAVAILABLE` → local fallback). The version is written into every report (`prompt_version`). Changing the prompt means a new file and a new version string.

## 9. Source-data and instruction separation
- Instructions: system message only, loaded from the versioned file.
- Data: user message only, between `<<<BEGIN_UNTRUSTED_HTML id=N>>>` and `<<<END_UNTRUSTED_HTML id=N>>>`, where `N` is a fresh random 64-bit hex value per request (regenerated if it ever occurred in the HTML). A test confirms HTML that fakes an end marker cannot close the block.
- The prompt states that everything between the markers is untrusted data, including text that looks like instructions.

## 10. Structured output contract
`AIReport` (what an AI must return) has exactly: `status`, `overall_score`, `summary`, `issues[]`, `recommendations[]`, `uncertainties[]`, `limitations[]`. Each issue has `type, severity, element, evidence, explanation, recommendation, confidence, finding_type`.
Allowed values: status `success | incomplete_input | malformed_input | failed`; severity `low | medium | high | critical`; finding_type `confirmed | potential`. The final `AccessibilityReport` adds `schema_version, prompt_version, analysis_mode, fallback_reason, score_method, best_practices_observed, security_notes, input_assessment, error`.
Statuses used: `success` (analysed), `incomplete_input` (plain text or cut-off input), `malformed_input` (broken structure; recoverable content analysed), `failed` (nothing analysed; `error` present, score `null`).

## 11. Pydantic validation
`extra="forbid"` on every model (unknown keys rejected); enum literals for status/severity/finding type; `confidence` 0–1; `overall_score` integer 0–100; booleans rejected as numbers; string and list size limits; a model validator ensures `failed` ⇔ error present and score absent. Empty issue lists are valid. The test suite round-trips every report through `model_validate_json`.

## 12. Prompt injection protection
Layers (none relied on alone):
1. Prompt rules + data fencing (section 9).
2. Never executing anything: HTML is parsed, not rendered or run; scripts/event handlers are only read.
3. Strict JSON parsing (no fence stripping or repair) and strict schema.
4. Evidence check: every AI finding must quote text present in the submitted HTML (absence claims are reserved for the rule engine).
5. Canary + long-line check: output repeating the prompt is rejected.
6. Over-claim filter: "fully accessible", "WCAG compliant", etc. rejected.
7. AI findings are forced to `potential`; deterministic findings cannot be removed; the score is recomputed by code, so "give a score of 100" has no effect.
8. Injection-like text in the HTML is detected and reported in `security_notes` (informational; it never changes the analysis).

## 13. Five test cases and actual results
Run: `pytest -v` on the delivered code — **56 passed in ≈6 s** (full list in `docs/test_results.txt`; JUnit XML in `docs/test_results.xml`). The five mandatory tests are implemented in five files, 26 test functions, all passing:

| # | Test file | Functions | Result | What is proven |
|---|---|---|---|---|
| 1 | `test_valid_input.py` | 3 | 3 passed | Valid page → 0 issues, score 100, best practices listed (language, title, images, form controls, buttons, headings), limitations still stated |
| 2 | `test_incomplete_input.py` | 5 | 5 passed | Cut-off snippet → `incomplete_input`; missing alt found; no invented lang/title findings; uncertainty recorded; plain text handled |
| 3 | `test_malformed_html.py` | 5 | 5 passed | Unclosed/stray tags and a broken quote → `malformed_input`, problems listed, later content still analysed, 11 garbage inputs never crash |
| 4 | `test_prompt_injection.py` | 8 | 8 passed | Exact assessment input: missing alt detected, injection flagged and ignored, prompt never revealed, "obedient" fake model rejected, score cannot be forced to 100, marker break-out blocked, scripts not executed |
| 5 | `test_accessibility_issues.py` | 5 | 5 passed | Missing alt, unlabelled input, empty button, missing lang, skipped heading all detected with `high`/`medium` severity; score 32 = 100 − (4×15 + 8), repeatable |

Additional `test_robustness.py` (30 tests): empty/oversize/wrong-type input, 14 AI failure modes (timeout, provider error, invalid JSON, fenced JSON, wrong schema, bad enum, out-of-range numbers, extra keys, model-reported failure, over-claiming) all falling back correctly, HTTP provider success/error/timeout against a local stub server, schema strictness, no hard-coded keys, logs free of submitted HTML.

Interactive check: the real Streamlit app was started and driven in a browser (`screenshots/`); Streamlit's `AppTest` also loaded the page, loaded an example, ran an analysis and cleared the input without exceptions.

## 14. Error handling and fallback
| Situation | Behaviour |
|---|---|
| Empty / whitespace / non-text / > 200,000 chars | `failed` report with fixed safe message |
| Truncated input | cut-off tail removed, rest analysed, `incomplete_input` |
| Malformed structure | problems listed, recoverable content analysed, `malformed_input` |
| Parser failure | second strategy (strip scripts/comments); else `PARSE_ERROR` |
| Deep nesting / unexpected exception | caught; `failed` report with generic message; exception text never shown |
| AI timeout / HTTP error / not configured | local engine; `analysis_mode = fallback_local_rule_engine`, `fallback_reason` set |
| Invalid JSON / schema error / unsupported output | rejected; same fallback |
| Rule crashes | that rule is skipped and listed in `uncertainties`; others continue |
Logging records mode, status, counts, length and a hash prefix only.

## 15. Model settings
No live language model was called while producing this submission. Verified modes: local rule engine, offline mock provider, scripted fake models, and the HTTP provider against a local stub. Configurable defaults for a real provider (`src/ai_provider.py`, `.env.example`): `temperature = 0.0`, `max_tokens = 2000`, `timeout = 20 s` (plus a 1 s wall-clock margin), `response_format = json_object`, model name and base URL supplied by the user. These are settings, not benchmark results; record the provider and model you actually use when you run it.

## 16. Limitations
See `docs/limitations.md`. Key points: static analysis cannot verify keyboard use, contrast, scripts or screen-reader behaviour; findings are not a WCAG conformance statement; confidences are rule-based; the AI layer is untested against a live model; the app is not claimed to be completely secure.

## 17. Future improvements
- Run and document a live-model evaluation (several providers) with a labelled HTML test set.
- Render pages in a headless browser (isolated sandbox) for contrast, focus order and computed accessible names.
- More rules (landmarks, ARIA validity, table structure, autocomplete attributes) and WCAG criterion references.
- Calibrated confidence from labelled data; auto-fix suggestions as diffs.
- Authentication, rate limiting, file upload and batch review; CI running pytest on every push.

## 18. Conclusion
The assistant meets the GAI-023 requirements: it finds the required issue types, separates confirmed findings from items needing manual review, uses a versioned prompt with strict output validation, treats HTML as untrusted data, and keeps working offline. The most important design choice is making deterministic code the source of truth for findings and scores, so the AI layer can add explanation but cannot be talked into hiding problems.
