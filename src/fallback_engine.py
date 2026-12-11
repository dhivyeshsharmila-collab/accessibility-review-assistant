"""Deterministic, offline accessibility rule engine.

This is the ground truth of the application: it needs no network and no API key, and
the AI layer can never remove or downgrade what it finds. Every finding carries:

* ``finding_type = "confirmed"``  - directly observable in the supplied HTML, or
* ``finding_type = "potential"``  - needs browser / manual / assistive-technology testing.

Evidence is always copied from the submitted HTML (see ``ParsedDocument.evidence_for``).
Static analysis cannot find every accessibility problem; see ``BASE_LIMITATIONS``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from bs4.element import Comment, Doctype, NavigableString, Tag

from .html_parser import ParsedDocument
from .schemas import SEVERITY_ORDER, Issue

BASE_LIMITATIONS = [
    "Static HTML analysis cannot verify actual keyboard usability or focus order.",
    "Colour contrast, focus visibility and CSS-generated content cannot be assessed from the supplied HTML alone.",
    "Content created or changed by JavaScript is not executed, so dynamic behaviour is not evaluated.",
    "Screen-reader announcements and reading order need testing with real assistive technology.",
    "This report is not a WCAG conformance statement; passing these automated checks does not make a page accessible.",
]

SCORE_METHOD = (
    "100 minus weighted penalties: confirmed findings critical 25 / high 15 / medium 8 / low 3; "
    "potential findings count at 25% (minimum 1 point each); floor 0. "
    "Calculated by code from the findings, never by the AI."
)
_CONFIRMED_WEIGHT = {"critical": 25, "high": 15, "medium": 8, "low": 3}


def compute_score(issues: list[Issue]) -> int:
    penalty = 0
    for i in issues:
        w = _CONFIRMED_WEIGHT[i.severity]
        penalty += w if i.finding_type == "confirmed" else max(1, round(w * 0.25))
    return max(0, 100 - penalty)


@dataclass
class EngineResult:
    issues: list[Issue] = field(default_factory=list)
    best_practices: list[str] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
_GENERIC_LINK_TEXT = {"click here", "here", "more", "read more", "learn more", "link", "this", "click", "details", "more info"}
_GENERIC_ALT = re.compile(r"^(image|img|photo|picture|graphic|icon|pic|logo)\s*\d*$", re.I)
_FILENAME_ALT = re.compile(r"\.(jpe?g|png|gif|svg|webp|bmp)$|^(img|dsc|image)[_-]?\d+", re.I)
_LANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_WIDGET_ROLES = {
    "checkbox", "radio", "switch", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "option",
    "slider", "spinbutton", "textbox", "combobox", "searchbox", "treeitem", "gridcell",
}
_EXEMPT_INPUT_TYPES = {"hidden", "submit", "reset", "button", "image"}
_NON_INTERACTIVE_TAGS = {"div", "span", "p", "li", "td", "section", "article", "img", "h1", "h2", "h3", "h4", "h5", "h6", "i", "b"}
_EVENT_ATTRS = ("onclick", "onmousedown", "onmouseup", "ondblclick")


def _tag_label(el: Tag) -> str:
    return re.sub(r"[^a-z0-9:-]", "", (el.name or "unknown").lower())[:40] or "unknown"


def _attr(el: Tag, name: str) -> str:
    v = el.get(name)
    if isinstance(v, list):
        v = " ".join(v)
    return str(v).strip() if v is not None else ""


def _is_hidden(el: Tag) -> bool:
    return el.has_attr("hidden") or _attr(el, "aria-hidden").lower() == "true"


class Context:
    def __init__(self, parsed: ParsedDocument):
        self.parsed = parsed
        self.soup = parsed.soup
        self.ids: dict[str, Tag] = {}
        self.id_counts: dict[str, int] = {}
        self.labels_for: dict[str, list[Tag]] = {}
        for el in self.soup.find_all(True):
            i = _attr(el, "id")
            if i:
                self.ids.setdefault(i, el)
                self.id_counts[i] = self.id_counts.get(i, 0) + 1
            if el.name == "label" and _attr(el, "for"):
                self.labels_for.setdefault(_attr(el, "for"), []).append(el)

    def content_text(self, el: Tag, depth: int = 0) -> str:
        """Text a screen reader would get from the element's content (bounded recursion)."""
        if depth > 40:
            return ""
        parts: list[str] = []
        for child in el.children:
            if isinstance(child, (Comment, Doctype)):
                continue
            if isinstance(child, NavigableString):
                parts.append(str(child))
            elif isinstance(child, Tag):
                if child.name in ("script", "style") or _is_hidden(child):
                    continue
                if child.name == "img":
                    parts.append(_attr(child, "alt"))
                elif child.name == "svg":
                    t = child.find("title")
                    parts.append(_attr(child, "aria-label") or (t.get_text(" ", strip=True) if t else ""))
                elif _attr(child, "aria-label"):
                    parts.append(_attr(child, "aria-label"))
                else:
                    parts.append(self.content_text(child, depth + 1))
        return " ".join(" ".join(parts).split())

    def labelledby_text(self, el: Tag) -> tuple[str, bool]:
        """(text, has_dangling_reference)"""
        ids = _attr(el, "aria-labelledby").split()
        texts, dangling = [], False
        for i in ids:
            target = self.ids.get(i)
            if target is None:
                dangling = True
            else:
                texts.append(_attr(target, "aria-label") or self.content_text(target))
        return " ".join(t for t in texts if t).strip(), dangling

    def accessible_name(self, el: Tag) -> str:
        """Simplified accessible-name computation (see limitations in docs)."""
        lb, _ = self.labelledby_text(el)
        if lb:
            return lb
        if _attr(el, "aria-label"):
            return _attr(el, "aria-label")
        tag = el.name
        if tag in ("input", "select", "textarea"):
            t = _attr(el, "type").lower() if tag == "input" else ""
            if tag == "input" and t in ("button", "submit", "reset"):
                v = _attr(el, "value")
                if v:
                    return v
                if t in ("submit", "reset"):
                    return "Submit" if t == "submit" else "Reset"  # browser default names
            if tag == "input" and t == "image":
                if _attr(el, "alt"):
                    return _attr(el, "alt")
            el_id = _attr(el, "id")
            for lab in self.labels_for.get(el_id, []) if el_id else []:
                txt = self.content_text(lab)
                if txt:
                    return txt
            parent_label = el.find_parent("label")
            if parent_label is not None:
                txt = self.content_text(parent_label)
                if txt:
                    return txt
            return _attr(el, "title")
        if tag == "img":
            return _attr(el, "alt") or _attr(el, "title")
        if tag in ("iframe", "frame"):
            return _attr(el, "title")
        if tag == "svg":
            t = el.find("title")
            return (t.get_text(" ", strip=True) if t else "") or _attr(el, "title")
        txt = self.content_text(el)
        return txt or _attr(el, "title")


def _issue(ctx: Context, el: Tag, type_: str, severity: str, explanation: str, recommendation: str,
           confidence: float, finding: str, evidence: Optional[str] = None, whole: bool = True) -> Issue:
    return Issue(
        type=type_, severity=severity, element=_tag_label(el),
        evidence=evidence or ctx.parsed.evidence_for(el, whole_element=whole),
        explanation=explanation, recommendation=recommendation,
        confidence=confidence, finding_type=finding,
    )


def _looks_icon_only(el: Tag) -> bool:
    for d in el.find_all(True):
        cls = " ".join(d.get("class", [])) if isinstance(d.get("class"), list) else str(d.get("class", ""))
        if d.name in ("svg", "i") or re.search(r"icon|glyph|fa-|material", cls, re.I):
            return True
    return False


# ---------------------------------------------------------------------------
# rules - each returns list[Issue]; best-practice notes are appended to ``res``
# ---------------------------------------------------------------------------
def rule_images(ctx: Context, res: EngineResult) -> list[Issue]:
    out, ok = [], 0
    imgs = ctx.soup.find_all("img")
    for el in imgs:
        role = _attr(el, "role").lower()
        if not el.has_attr("alt"):
            if role in ("presentation", "none") or _attr(el, "aria-hidden").lower() == "true":
                ok += 1
                continue
            out.append(_issue(
                ctx, el, "Missing alt text", "high",
                "The image has no alt attribute, so screen readers may read the file name or skip the image.",
                "Add a meaningful alt attribute describing the image, or alt=\"\" if the image is purely decorative.",
                0.98, "confirmed", whole=False))
            continue
        alt = _attr(el, "alt")
        if alt and (_GENERIC_ALT.match(alt) or _FILENAME_ALT.search(alt)):
            out.append(_issue(
                ctx, el, "Possibly unhelpful alt text", "low",
                "The alt text looks like a generic word or a file name, which does not describe the image.",
                "Replace it with a short description of what the image shows or why it is there.",
                0.6, "potential", whole=False))
        elif len(alt) > 150:
            out.append(_issue(
                ctx, el, "Very long alt text", "low",
                "Very long alt text can be tiring for screen reader users; the right length depends on the image's purpose.",
                "Keep alt text short; move long descriptions into nearby text or a caption.",
                0.4, "potential", whole=False))
        else:
            ok += 1
    for el in ctx.soup.find_all("input", attrs={"type": re.compile(r"^image$", re.I)}):
        if not (_attr(el, "alt") or _attr(el, "aria-label") or _attr(el, "title") or ctx.labelledby_text(el)[0]):
            out.append(_issue(
                ctx, el, "Missing alt text", "high",
                "The image button has no alt text or label, so its purpose is not announced.",
                "Add an alt attribute that describes the button's action, for example alt=\"Search\".",
                0.95, "confirmed", whole=False))
    if imgs and ok == len(imgs):
        res.best_practices.append(f"All {len(imgs)} image(s) have an alt attribute (or are marked decorative).")
    return out


def rule_form_controls(ctx: Context, res: EngineResult) -> list[Issue]:
    out, labelled, total = [], 0, 0
    for el in ctx.soup.find_all(["input", "select", "textarea"]):
        if el.name == "input" and _attr(el, "type").lower() in _EXEMPT_INPUT_TYPES:
            continue
        total += 1
        name = ctx.accessible_name(el)
        if not name:
            hint = " A placeholder is not a substitute for a label." if _attr(el, "placeholder") else ""
            out.append(_issue(
                ctx, el, "Form input without associated label", "high",
                "The form control has no associated <label>, aria-label or aria-labelledby, so assistive technology cannot "
                "announce what to enter." + hint,
                "Add a <label for=\"...\"> that matches the control's id, wrap the control in a <label>, or add an aria-label.",
                0.95, "confirmed", whole=False))
            continue
        labelled += 1
        has_real = (_attr(el, "aria-label") or ctx.labelledby_text(el)[0] or ctx.labels_for.get(_attr(el, "id"), [])
                    or el.find_parent("label") is not None)
        if not has_real and _attr(el, "title"):
            out.append(_issue(
                ctx, el, "Form control labelled only by title attribute", "low",
                "Only the title attribute names this control. Title is exposed inconsistently and is not visible to many users.",
                "Add a visible <label> for the control.",
                0.6, "potential", whole=False))
    if total and labelled == total:
        res.best_practices.append(f"All {total} form control(s) have an accessible name.")
    # dangling label / aria-labelledby references
    for lab_for, labels in ctx.labels_for.items():
        if lab_for not in ctx.ids:
            if ctx.parsed.kind == "document":
                out.append(_issue(
                    ctx, labels[0], "Label references a non-existent control", "medium",
                    "The label's for attribute points to an id that does not exist in the document, so it labels nothing.",
                    "Make the label's for value match the id of the control it describes.",
                    0.85, "confirmed", whole=False))
            else:
                res.uncertainties.append(
                    "A <label> refers to an id that is not in the snippet; the control may exist elsewhere on the page, so it was not reported.")
    for el in ctx.soup.find_all(attrs={"aria-labelledby": True}):
        _, dangling = ctx.labelledby_text(el)
        if dangling and ctx.parsed.kind == "document":
            out.append(_issue(
                ctx, el, "aria-labelledby points to a missing id", "medium",
                "aria-labelledby refers to an id that does not exist in the document.",
                "Correct the id reference or use aria-label instead.", 0.85, "confirmed", whole=False))
        elif dangling:
            res.uncertainties.append("An aria-labelledby reference points to an id that is not in the snippet; it was not reported.")
    return out


def rule_buttons(ctx: Context, res: EngineResult) -> list[Issue]:
    out, ok, total = [], 0, 0
    for el in ctx.soup.find_all(True):
        is_btn = el.name == "button" or _attr(el, "role").lower() == "button" or (
            el.name == "input" and _attr(el, "type").lower() == "button")
        if not is_btn:
            continue
        total += 1
        if ctx.accessible_name(el):
            ok += 1
            continue
        empty = not el.get_text(strip=True) and not el.find(True)
        icon = (not empty) and _looks_icon_only(el)
        if empty:
            why, conf = "The button is completely empty: it has no text, child elements or ARIA label.", 0.97
        elif icon:
            why, conf = "The button seems to contain only an icon with no text alternative, so its purpose is not announced.", 0.9
        else:
            why, conf = "The button has no text, aria-label or labelled image, so its purpose is not announced.", 0.9
        out.append(_issue(
            ctx, el, "Button without accessible name", "high", why,
            "Add visible text, or an aria-label (for example aria-label=\"Close\") that describes the action.",
            conf, "confirmed"))
    if total and ok == total:
        res.best_practices.append(f"All {total} button(s) have an accessible name.")
    return out


def rule_links(ctx: Context, res: EngineResult) -> list[Issue]:
    out, ok, total = [], 0, 0
    for el in ctx.soup.find_all(["a", "area"]):
        is_link = el.has_attr("href") or _attr(el, "role").lower() == "link"
        if not is_link:
            continue
        total += 1
        name = ctx.accessible_name(el) if el.name == "a" else (_attr(el, "alt") or _attr(el, "aria-label"))
        if not name:
            empty = el.name == "a" and not el.get_text(strip=True) and not el.find(True)
            out.append(_issue(
                ctx, el, "Link without accessible name", "high",
                "The link is completely empty, so screen reader users hear only \"link\"." if empty else
                "The link has no text, aria-label or labelled image, so its destination is not announced.",
                "Add descriptive link text, or an aria-label / image alt text that says where the link goes.",
                0.97 if empty else 0.9, "confirmed"))
            continue
        ok += 1
        if name.lower().strip(" .!:") in _GENERIC_LINK_TEXT:
            out.append(_issue(
                ctx, el, "Non-descriptive link text", "low",
                "Generic link text such as \"click here\" does not make sense when links are read out of context.",
                "Use text that describes the destination, for example \"Download the 2025 annual report\".",
                0.7, "potential"))
        if _attr(el, "href").lower().startswith("javascript:"):
            out.append(_issue(
                ctx, el, "Link uses a javascript: URL", "low",
                "A javascript: URL may not behave like a real link for keyboard and assistive technology users. (The code was not run.)",
                "Use a real destination URL, or use a <button> if the element performs an action.",
                0.6, "potential", whole=False))
    if total and ok == total:
        res.best_practices.append(f"All {total} link(s) have an accessible name.")
    return out


def rule_document(ctx: Context, res: EngineResult) -> list[Issue]:
    out: list[Issue] = []
    soup = ctx.soup
    if ctx.parsed.kind != "document":
        res.uncertainties.append(
            "The input has no <html> document root, so page-level checks (document language, page title) could not be assessed.")
        return out
    html_el = soup.find("html")
    if html_el is None:
        out.append(Issue(
            type="Missing document language", severity="high", element="html",
            evidence="[absent] No <html> element was found, so no lang attribute is present.",
            explanation="Without a document language, screen readers may pronounce the content with the wrong voice.",
            recommendation="Add lang to the root element, for example <html lang=\"en\">.",
            confidence=0.9, finding_type="confirmed"))
    else:
        lang = _attr(html_el, "lang") or _attr(html_el, "xml:lang")
        if not lang:
            out.append(_issue(
                ctx, html_el, "Missing document language", "high",
                "The <html> element has no lang attribute, so screen readers may pronounce the content with the wrong voice.",
                "Add a valid language code, for example <html lang=\"en\">.", 0.97, "confirmed", whole=False))
        elif not _LANG_RE.match(lang):
            out.append(_issue(
                ctx, html_el, "Invalid document language code", "medium",
                "The lang value does not look like a valid language tag (for example en, en-GB, ta).",
                "Use a valid BCP 47 language code such as \"en\".", 0.75, "potential", whole=False))
        else:
            res.best_practices.append(f"Document language is declared (lang=\"{lang}\").")
    titles = [t for t in soup.find_all("title") if t.find_parent("svg") is None]
    if not titles or not titles[0].get_text(strip=True):
        out.append(Issue(
            type="Missing page title", severity="medium", element="title",
            evidence=(ctx.parsed.evidence_for(titles[0]) if titles else "[absent] No <title> element was found in the supplied HTML."),
            explanation="The page has no title (or an empty one). The title is the first thing a screen reader announces and is used in browser tabs.",
            recommendation="Add a short, unique <title> inside <head>, for example <title>Contact us - Example Co</title>.",
            confidence=0.97, finding_type="confirmed"))
    else:
        res.best_practices.append("Page has a non-empty <title>.")
    for m in soup.find_all("meta", attrs={"name": re.compile(r"^viewport$", re.I)}):
        content = _attr(m, "content").lower().replace(" ", "")
        mx = re.search(r"maximum-scale=([0-9.]+)", content)
        if "user-scalable=no" in content or "user-scalable=0" in content or (mx and float(mx.group(1)) <= 1.0):
            out.append(_issue(
                ctx, m, "Zoom disabled by viewport meta tag", "medium",
                "Disabling pinch-zoom makes the page hard to use for people with low vision.",
                "Remove user-scalable=no and maximum-scale limits from the viewport meta tag.", 0.9, "confirmed", whole=False))
    return out


def rule_headings(ctx: Context, res: EngineResult) -> list[Issue]:
    out: list[Issue] = []
    heads = ctx.soup.find_all(re.compile(r"^h[1-6]$"))
    if not heads:
        return out
    prev = 0
    h1_count = 0
    ok = True
    for h in heads:
        lvl = int(h.name[1])
        if lvl == 1:
            h1_count += 1
        if not h.get_text(strip=True) and not ctx.content_text(h):
            ok = False
            out.append(_issue(ctx, h, "Empty heading", "medium",
                              "The heading has no text, so screen reader users meet an empty landmark in the page outline.",
                              "Add heading text or remove the empty heading.", 0.95, "confirmed"))
        if prev and lvl > prev + 1:
            ok = False
            out.append(_issue(
                ctx, h, "Heading level skipped", "medium",
                f"The heading jumps from h{prev} to h{lvl}. Skipped levels make the page outline confusing for screen reader users.",
                f"Use h{prev + 1} here (style it with CSS if a different size is wanted).", 0.9, "confirmed"))
        elif not prev and lvl > 1 and ctx.parsed.kind == "document":
            ok = False
            out.append(_issue(
                ctx, h, "Page does not start with an h1", "low",
                f"The first heading is h{lvl}. Pages normally start with one h1 that names the page.",
                "Start the page outline with an h1.", 0.6, "potential"))
        prev = lvl
    if h1_count > 1:
        ok = False
        out.append(_issue(ctx, [h for h in heads if h.name == "h1"][1], "Multiple h1 headings", "low",
                          "More than one h1 can blur the page's main topic; some designs do use several.",
                          "Check whether a single h1 describes the page and demote the others.", 0.5, "potential"))
    if ok:
        res.best_practices.append("Heading levels follow a logical order.")
    return out


def rule_empty_and_named_controls(ctx: Context, res: EngineResult) -> list[Issue]:
    """Empty interactive elements (rule 8) and other controls that need an accessible name (rule 9)."""
    out: list[Issue] = []
    for el in ctx.soup.find_all(True):
        role = _attr(el, "role").lower()
        # rule 8 - custom widgets & empty native controls
        if role in _WIDGET_ROLES and el.name not in ("input", "select", "textarea", "button", "a"):
            if not ctx.accessible_name(el):
                out.append(_issue(ctx, el, "Empty interactive element", "high",
                                  f"This element has role=\"{role}\" but no text or label, so assistive technology cannot name it.",
                                  "Add visible text or an aria-label that describes the control.", 0.9, "confirmed"))
        elif el.name == "summary" and not ctx.accessible_name(el):
            out.append(_issue(ctx, el, "Empty interactive element", "high",
                              "The <summary> that toggles the disclosure widget has no text.",
                              "Add text that describes what will be revealed.", 0.95, "confirmed"))
        elif el.name == "select" and not el.find("option"):
            out.append(_issue(ctx, el, "Empty interactive element", "medium",
                              "The <select> has no <option> elements, so there is nothing to choose.",
                              "Add options, or remove the control if it is filled by script (then test it manually).", 0.85, "confirmed"))
        elif el.name == "label" and not ctx.content_text(el) and not el.find(["input", "select", "textarea"]):
            out.append(_issue(ctx, el, "Empty label element", "medium",
                              "The <label> has no text, so it cannot name its control.",
                              "Put descriptive text inside the label.", 0.9, "confirmed"))
        elif el.has_attr("tabindex") and not role and el.name in ("div", "span", "li", "p") and not ctx.accessible_name(el):
            ti = _attr(el, "tabindex")
            if re.fullmatch(r"-?\d+", ti) and int(ti) >= 0:
                out.append(_issue(ctx, el, "Focusable element without a name", "medium",
                                  "The element can receive keyboard focus but has no text or label, so focus lands on something unnamed.",
                                  "Give it a name and a role, or remove tabindex if it is not interactive.", 0.7, "potential"))
        # rule 9 - other elements that need names
        if el.name in ("iframe", "frame") and not ctx.accessible_name(el):
            out.append(_issue(ctx, el, "Frame without accessible name", "medium",
                              "The frame has no title, so screen reader users cannot tell what it contains.",
                              "Add a short title attribute, for example title=\"Store location map\".", 0.9, "confirmed", whole=False))
        elif (el.name == "svg" and role == "img" or role == "img" and el.name != "img") and not ctx.accessible_name(el):
            out.append(_issue(ctx, el, "Graphic without accessible name", "medium",
                              "The element is exposed as an image (role=\"img\") but has no accessible name.",
                              "Add aria-label, or a <title> inside the SVG, or hide it with aria-hidden=\"true\" if decorative.",
                              0.85, "confirmed"))
        elif el.name == "area" and el.has_attr("href") and not (_attr(el, "alt") or _attr(el, "aria-label")):
            out.append(_issue(ctx, el, "Image-map area without accessible name", "high",
                              "The clickable image-map area has no alt text.",
                              "Add an alt attribute describing the area's destination.", 0.95, "confirmed", whole=False))
    return out


def rule_manual_review(ctx: Context, res: EngineResult) -> list[Issue]:
    """Rule 10 - things static HTML can only *hint* at. Always reported as 'potential'."""
    out: list[Issue] = []
    soup = ctx.soup
    for el in soup.find_all(True):
        role = _attr(el, "role").lower()
        if el.name in _NON_INTERACTIVE_TAGS and not role and not el.has_attr("tabindex") \
                and any(el.has_attr(a) for a in _EVENT_ATTRS):
            out.append(_issue(ctx, el, "Click handler on non-interactive element", "medium",
                              "A mouse event handler is on an element that is not a button or link, so keyboard and screen reader users may be unable to use it. (The handler was not run.)",
                              "Use a real <button> or <a href>, or add role, tabindex and keyboard handling.",
                              0.6, "potential", whole=False))
        ti = _attr(el, "tabindex")
        if re.fullmatch(r"\d+", ti) and int(ti) > 0:
            out.append(_issue(ctx, el, "Positive tabindex", "medium",
                              "A tabindex above 0 changes the natural keyboard order and often creates a confusing tab sequence.",
                              "Use tabindex=\"0\" or \"-1\" only, and fix the order by changing the HTML order.",
                              0.8, "potential", whole=False))
        if _attr(el, "aria-hidden").lower() == "true" and (
                (el.name == "a" and el.has_attr("href")) or el.name in ("button", "input", "select", "textarea")
                or (re.fullmatch(r"\d+", _attr(el, "tabindex")) is not None)):
            out.append(_issue(ctx, el, "Focusable element hidden from assistive technology", "high",
                              "aria-hidden=\"true\" is set on an element that can receive keyboard focus, so focus can land on something screen readers ignore.",
                              "Remove aria-hidden, or make the element non-focusable (disabled / tabindex=\"-1\").",
                              0.7, "potential", whole=False))
        if el.name in ("video", "audio"):
            has_track = el.find("track", attrs={"kind": re.compile(r"captions|subtitles", re.I)}) is not None
            if el.name == "video" and not has_track:
                out.append(_issue(ctx, el, "Media may need captions or a transcript", "medium",
                                  "No captions track was found in the markup. Captions might be provided another way, so this needs manual review.",
                                  "Provide captions (<track kind=\"captions\">) and a transcript where speech or sound carries meaning.",
                                  0.55, "potential", whole=False))
            if el.has_attr("autoplay"):
                out.append(_issue(ctx, el, "Autoplaying media", "medium",
                                  "Media that starts by itself can disturb screen reader users and people with attention difficulties.",
                                  "Remove autoplay or provide a clearly visible pause control.", 0.6, "potential", whole=False))
        if el.name in ("marquee", "blink"):
            out.append(_issue(ctx, el, f"Moving or blinking content (<{el.name}>)", "medium",
                              "Moving or blinking content is hard to read and can be disorienting.",
                              "Replace it with static content, or give users a way to pause it.", 0.8, "potential", whole=False))
        if el.name == "meta" and _attr(el, "http-equiv").lower() == "refresh":
            m = re.match(r"\s*(\d+)", _attr(el, "content"))
            if m and int(m.group(1)) > 0:
                out.append(_issue(ctx, el, "Timed page refresh or redirect", "medium",
                                  "A timed refresh can take users away from content before they finish reading it.",
                                  "Avoid automatic refresh; let users trigger navigation.", 0.7, "potential", whole=False))
        if el.name == "table" and not el.find("th") and ctx.parsed.kind != "plain_text":
            out.append(_issue(ctx, el, "Data table may lack header cells", "medium",
                              "No <th> cells were found. If this table holds data, screen readers cannot link cells to headers. Layout tables would not need them.",
                              "Add <th scope=\"col\"> / <th scope=\"row\"> header cells (and a <caption>) for data tables.",
                              0.5, "potential", whole=False))
    # inline colour usage -> contrast can't be checked statically (one aggregated finding)
    coloured = [e for e in soup.find_all(style=True) if re.search(r"(^|;)\s*(background(-color)?|color)\s*:", _attr(e, "style"), re.I)]
    if coloured:
        out.append(_issue(ctx, coloured[0], "Colour contrast needs manual checking", "low",
                          f"{len(coloured)} element(s) set colours inline. Contrast depends on the final rendered colours and cannot be calculated from static HTML.",
                          "Check text/background contrast with a contrast checker (WCAG AA needs 4.5:1 for normal text).",
                          0.35, "potential", whole=False))
    # duplicate ids break label / ARIA references
    dups = [i for i, n in ctx.id_counts.items() if n > 1]
    if dups:
        first = [e for e in soup.find_all(id=dups[0])][1]
        out.append(_issue(ctx, first, "Duplicate id attribute", "medium",
                          "The same id is used more than once, so labels and ARIA references to it may point to the wrong element.",
                          "Make every id unique within the page.", 0.75, "potential", whole=False))
    return out


RULES: list[tuple[str, Callable[[Context, EngineResult], list[Issue]]]] = [
    ("images", rule_images),
    ("form_controls", rule_form_controls),
    ("buttons", rule_buttons),
    ("links", rule_links),
    ("document", rule_document),
    ("headings", rule_headings),
    ("empty_and_named_controls", rule_empty_and_named_controls),
    ("manual_review", rule_manual_review),
]


def run_engine(parsed: ParsedDocument) -> EngineResult:
    """Run every rule. One failing rule never stops the others."""
    res = EngineResult()
    if parsed.soup is None or parsed.kind in ("plain_text", "unknown"):
        return res
    ctx = Context(parsed)
    seen: set[tuple[str, str, str]] = set()
    for name, rule in RULES:
        try:
            for issue in rule(ctx, res):
                key = (issue.type, issue.element, issue.evidence)
                if key not in seen:
                    seen.add(key)
                    res.issues.append(issue)
        except RecursionError:
            res.uncertainties.append(f"Rule '{name}' skipped because the HTML is nested too deeply.")
        except Exception:
            res.uncertainties.append(f"Rule '{name}' could not be completed; its results are missing from this report.")
    if parsed.soup.find("script"):
        res.uncertainties.append("The snippet contains <script> elements. They were NOT executed, so changes made by scripts are not evaluated.")
    if parsed.soup.find("style") or parsed.soup.find(style=True):
        res.uncertainties.append("CSS can hide, move or recolour content; visual presentation was not evaluated.")
    res.issues.sort(key=lambda i: (-SEVERITY_ORDER[i.severity], i.finding_type != "confirmed"))
    return res
