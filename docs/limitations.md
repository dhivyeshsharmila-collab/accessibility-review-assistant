# Limitations and remaining risks

## What static HTML analysis cannot do
- Verify real keyboard usability, focus order or focus visibility.
- Calculate colour contrast, or see anything CSS hides, moves or generates.
- Evaluate content created or changed by JavaScript (scripts are never executed).
- Replace testing with screen readers and real users.
- Prove WCAG conformance. A score of 100 only means these automated rules found nothing.

## Rule-engine limits
- The accessible-name calculation is a simplified version of the W3C algorithm (aria-labelledby, aria-label, native labels, alt, content, title). Unusual combinations may be misjudged.
- `confirmed` means "visible in the markup", not "certain in every browser"; confidences are fixed per rule, not statistically calibrated.
- Fragments have no `<html>`/`<head>`, so language and title are reported as *uncertain*, not as failures. A label whose `for` target is outside the snippet is also not reported.
- Severity and the score weights are a documented design choice, not a standard.
- Malformed HTML is interpreted by Python's `html.parser`; browsers may build a different tree. Only unterminated double quotes in start tags and a truncated final tag/comment are repaired.
- Only a fixed list of checks is implemented (see `src/fallback_engine.py`); many WCAG criteria are not covered.

## AI-layer limits
- **No live model run was performed for this submission.** Tested paths: local engine, offline mock, scripted "bad model" fakes, and the HTTP provider against a local stub server. Behaviour with a real hosted model is untested and model-specific settings (`AI_MODEL`, temperature, max tokens, timeout) are configuration, not benchmarked results.
- Schema, evidence, canary and over-claim checks cannot detect a plausible-but-wrong *potential* finding that quotes real HTML, or a paraphrased prompt leak. The canary catches verbatim leaks only.
- Prompt injection defences reduce risk; they are not proof of immunity.

## Security limits
- Not claimed to be completely secure. No authentication, rate limiting or abuse protection is implemented; deploy behind appropriate controls.
- The UI inserts only fixed enum values into the one `unsafe_allow_html` block; all submitted text goes through `st.code` / `st.text`. Future UI changes must keep this rule.
- Input limit is 200,000 characters; extremely deep nesting is handled defensively (recursion guard) but can still make analysis fail with a safe error.
- The OpenAI-compatible provider sends the submitted HTML to whichever server `AI_BASE_URL` names. Users must only point it at services they trust with that content.
- Logs record length, a 12-character hash prefix, counts and mode only.
