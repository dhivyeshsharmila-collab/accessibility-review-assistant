"""Streamlit front-end for the Generative AI Accessibility Review Assistant (GAI-023).

Submitted HTML is only displayed inside st.code / st.text (never rendered as HTML)
and is never executed.
"""
from __future__ import annotations

import json

import streamlit as st

from src.ai_provider import AIProviderNotConfigured, ProviderSettings, get_provider
from src.analyzer import review_html
from src.examples import EXAMPLES
from src.schemas import PROMPT_VERSION
from src.security import MAX_INPUT_CHARS, SAFE_MESSAGES, md_escape

st.set_page_config(page_title="Accessibility Review Assistant", page_icon="♿", layout="wide")

# Static CSS only - no submitted content is ever inserted into this block.
st.markdown(
    """
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
.hero {background: linear-gradient(135deg,#0b3c5d,#1d6f8c); color:#fff; padding:1.4rem 1.6rem; border-radius:14px; margin-bottom:1rem;}
.hero h1 {margin:0; font-size:1.8rem; color:#fff;} .hero p {margin:.4rem 0 0; opacity:.92;}
.pill {display:inline-block; padding:.15rem .6rem; border-radius:999px; font-size:.78rem; font-weight:600; margin-right:.3rem;}
.pill-critical {background:#7f1d1d; color:#fff;} .pill-high {background:#fee2e2; color:#991b1b;}
.pill-medium {background:#ffedd5; color:#9a3412;} .pill-low {background:#fef9c3; color:#854d0e;}
.pill-confirmed {background:#dbeafe; color:#1e40af;} .pill-potential {background:#ede9fe; color:#5b21b6;}
@media (max-width: 700px) {.hero h1 {font-size:1.4rem;}}
</style>
<div class="hero"><h1>♿ Accessibility Review Assistant</h1>
<p>Paste an HTML snippet. The app finds common accessibility problems, explains them in plain English and suggests fixes.
It treats your HTML as untrusted data and never runs it.</p></div>
""",
    unsafe_allow_html=True,
)

ICON = {"critical": "⛔", "high": "🔴", "medium": "🟠", "low": "🟡"}
MODE_TEXT = {
    "local_rule_engine": "Local rule engine (offline, deterministic)",
    "local_mock_ai": "Mock AI pipeline (offline simulation)",
    "ai_assisted": "AI-assisted (validated)",
    "fallback_local_rule_engine": "Fallback: local rule engine (AI step failed)",
    "none": "No analysis",
}

# ---------------------------------------------------------------- state & callbacks
st.session_state.setdefault("html_input", "")
st.session_state.setdefault("report", None)


def _load_example(name: str):
    st.session_state["html_input"] = EXAMPLES[name]
    st.session_state["report"] = None


def _clear():
    st.session_state["html_input"] = ""
    st.session_state["report"] = None


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    env_default = ProviderSettings.from_env().provider
    options = {"Local rule engine (offline)": "none", "Mock AI pipeline (offline)": "mock",
               "OpenAI-compatible API (needs env vars)": "openai_compatible"}
    default_idx = list(options.values()).index(env_default) if env_default in options.values() else 0
    choice = st.selectbox("Analysis mode", list(options), index=default_idx,
                          help="No API key is needed. If an AI provider fails, the app falls back to the local rule engine.")
    timeout = st.slider("AI timeout (seconds)", 5, 60, 20)
    st.caption(f"Prompt version: `{PROMPT_VERSION}`")
    st.markdown("**About**\n\nStatic HTML analysis cannot find every accessibility problem. "
                "Findings marked *potential* need manual or browser testing. This tool does not certify WCAG compliance.")

# ---------------------------------------------------------------- input
left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("1. HTML input")
    st.text_area("HTML code", key="html_input", height=320, max_chars=MAX_INPUT_CHARS,
                 placeholder="<html lang=\"en\">...</html>", label_visibility="collapsed")
    b1, b2, _ = st.columns([1.2, 1, 2])
    analyze = b1.button("Analyze HTML", type="primary", use_container_width=True)
    b2.button("Clear input", on_click=_clear, use_container_width=True)
with right:
    st.subheader("Example snippets")
    st.caption("Click to load an example into the input box.")
    for name in EXAMPLES:
        st.button(name, key=f"ex_{name}", on_click=_load_example, args=(name,), use_container_width=True)

# ---------------------------------------------------------------- run
if analyze:
    provider = None
    try:
        provider = get_provider(ProviderSettings.from_env(options[choice]))
    except AIProviderNotConfigured:
        st.warning(SAFE_MESSAGES["AI_NOT_CONFIGURED"] + " Using the local rule engine instead.")
    with st.spinner("Analyzing HTML..."):
        st.session_state["report"] = review_html(st.session_state["html_input"], provider=provider, timeout=float(timeout))

# ---------------------------------------------------------------- results
report = st.session_state["report"]
st.divider()
st.subheader("2. Results")
if report is None:
    st.info("Paste HTML or load an example, then press **Analyze HTML**.")
elif report.status == "failed":
    st.error(report.error.message)
    with st.expander("Structured JSON output", expanded=True):
        st.json(json.loads(report.to_json()))
else:
    if report.status == "incomplete_input":
        st.warning("The input looks incomplete. Only the readable part was analysed.")
    elif report.status == "malformed_input":
        st.warning("The HTML is malformed. Recoverable content was analysed.")
    if report.fallback_reason:
        st.warning("AI analysis was not used: " + SAFE_MESSAGES.get(report.fallback_reason, "the AI step failed")
                   + " Showing the local rule-engine result.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Score (rule-based)", f"{report.overall_score}/100", help=report.score_method)
    c2.metric("Confirmed issues", len(report.confirmed))
    c3.metric("Potential (manual review)", len(report.potential))
    c4.metric("Status", report.status.replace("_", " "))
    st.caption(f"Analysis mode: **{MODE_TEXT[report.analysis_mode]}** · Prompt `{report.prompt_version}`")
    st.write(report.summary)
    for note in report.security_notes:
        st.info("🛡️ " + note)

    tab_issues, tab_rec, tab_good, tab_unc, tab_json = st.tabs(
        ["Issues", "Recommendations", "Good practices", "Uncertainty & limits", "JSON output"])

    with tab_issues:
        if not report.issues:
            st.success("No issues were detected by the automated checks. Manual testing is still required.")
        for group, title in ((report.confirmed, "Confirmed findings"), (report.potential, "Potential issues - need manual / browser testing")):
            if group:
                st.markdown(f"##### {title}")
            for n, it in enumerate(group, 1):
                label = f"{ICON[it.severity]} {it.severity.upper()} · {md_escape(it.type)} · <{md_escape(it.element)}>"
                with st.expander(label, expanded=(it.finding_type == "confirmed" and n <= 3)):
                    st.markdown(f'<span class="pill pill-{it.severity}">{it.severity}</span>'
                                f'<span class="pill pill-{it.finding_type}">{it.finding_type}</span>',
                                unsafe_allow_html=True)  # only fixed enum values are inserted here
                    st.text("Why it matters: " + it.explanation)
                    st.text("How to fix: " + it.recommendation)
                    st.text(f"Confidence: {it.confidence:.0%}")
                    st.caption("Evidence from your HTML:")
                    st.code(it.evidence, language="html")

    with tab_rec:
        for r in report.recommendations:
            st.text("• " + r)
    with tab_good:
        if report.best_practices_observed:
            for g in report.best_practices_observed:
                st.text("✓ " + g)
        else:
            st.caption("No positive findings could be confirmed from this input.")
    with tab_unc:
        st.markdown("**Uncertainties**")
        for u in report.uncertainties or ["None recorded."]:
            st.text("• " + u)
        st.markdown("**Limitations**")
        for l in report.limitations:
            st.text("• " + l)
        if report.input_assessment.parse_problems:
            st.markdown("**Parser notes**")
            for p in report.input_assessment.parse_problems:
                st.text("• " + p)
    with tab_json:
        payload = report.to_json()
        st.download_button("Download JSON report", payload, file_name="accessibility_report.json", mime="application/json")
        st.json(json.loads(payload))
