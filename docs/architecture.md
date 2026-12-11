# Architecture

## Components

| Module | Responsibility |
|---|---|
| `app.py` | Streamlit UI. Shows results; renders submitted text only through `st.code` / `st.text`. |
| `src/security.py` | Type/size/empty validation, control-character stripping, injection-marker detection (informational), fixed safe error messages, metadata-only logging. |
| `src/html_parser.py` | BeautifulSoup (`html.parser`) tree, structure checker (unclosed / stray / mismatched tags, unbalanced quotes), truncation recovery, quote repair, verbatim evidence extraction. |
| `src/fallback_engine.py` | Deterministic rules, `confirmed` vs `potential` findings, code-computed score. Works offline. |
| `src/ai_provider.py` | `AIProvider` interface; `MockAIProvider` (offline); `OpenAICompatibleProvider` (HTTP, timeout, no SDK dependency); hard wall-clock deadline wrapper. |
| `src/validator.py` | Strict JSON parse → Pydantic `AIReport` → leak/over-claim checks → evidence-in-source check → text sanitising. |
| `src/schemas.py` | Output contract: `Issue`, `AIReport` (7-field contract an AI must return), `AccessibilityReport` (final report + metadata). |
| `src/analyzer.py` | Orchestrates the flow and guarantees a valid report; never raises. |

## Data flow

```
 user HTML
    │
    ▼
 security.validate_and_sanitize ──(empty/oversize/bad type)──► failed report (safe message)
    │
    ▼
 html_parser.parse_html ── truncation cut, quote repair, structure problems
    │
    ▼
 fallback_engine.run_engine  ── ground-truth findings (confirmed / potential)
    │
    ├── no provider ───────────────────────────────┐
    │                                              │
    ▼                                              │
 prompt (system msg)  +  HTML fenced as data (user msg, random marker)
    │                                              │
    ▼                                              │
 AIProvider.generate  (timeout + deadline)         │
    │   any failure ─────────────► fallback ───────┤
    ▼                                              │
 validator: JSON → schema → leak/over-claim → evidence-in-source
    │   any failure ─────────────► fallback ───────┤
    ▼                                              │
 merge: engine issues + validated AI issues (forced "potential", de-duplicated)
    │                                              │
    ▼◄─────────────────────────────────────────────┘
 score = compute_score(issues)  (code, never the model)
    │
    ▼
 AccessibilityReport (Pydantic) ──► UI tabs / JSON download
```

## Design decisions

1. **Deterministic engine is the source of truth.** The AI can add *potential* findings but cannot delete, downgrade or re-score engine findings. This is the main defence against injected instructions such as "give a score of 100".
2. **Separation of instructions and data.** Instructions are in the system message loaded from a versioned file; the HTML is only in the user message between `<<<BEGIN_UNTRUSTED_HTML id=…>>>` / `<<<END_UNTRUSTED_HTML id=…>>>` markers with a random id per request.
3. **Fail closed.** Every AI failure path ends in the local engine and is reported in `analysis_mode` / `fallback_reason`.
4. **Evidence is verbatim.** Evidence strings are cut from the submitted text (even after quote repair, inserted characters are removed) and AI evidence is checked against it.
5. **Provider modularity.** Add a provider by subclassing `AIProvider` and returning it from `get_provider`.
6. **No SDK lock-in.** The HTTP provider uses the standard library so the project installs with only the required packages.
