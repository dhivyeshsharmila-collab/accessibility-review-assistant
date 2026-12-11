"""Safe HTML parsing.

The submitted HTML is only ever *parsed* into a tree (BeautifulSoup + html.parser).
It is never rendered, executed or fetched. The module also:

* detects malformed structure (unclosed / mismatched / stray tags, unbalanced quotes),
* detects truncated input (cut off in the middle of a tag or comment),
* recovers what it can, so the rules can still analyse the readable part,
* provides ``evidence_for`` which returns text copied verbatim from the submitted HTML.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Optional

from bs4 import BeautifulSoup
from bs4.element import Tag

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "param", "source", "track", "wbr",
}
# Tags whose end tag may legally be omitted - not reported as "unclosed".
OPTIONAL_END = {
    "html", "head", "body", "p", "li", "dt", "dd", "tr", "td", "th", "thead", "tbody",
    "tfoot", "option", "optgroup", "colgroup", "caption",
}
IMPLIED_CLOSE = {
    "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "option": {"option"},
    "tr": {"tr", "td", "th"}, "td": {"td", "th"}, "th": {"td", "th"},
    "thead": {"tbody", "tfoot"}, "tbody": {"thead", "tbody", "tfoot"},
}
MAX_PROBLEMS = 10

_START_TAG_RE = re.compile(r"<[A-Za-z][^\s/>]*(?:\"[^\"]*\"|'[^']*'|[^'\">])*>")


class _StructureChecker(HTMLParser):
    """Tracks the open-tag stack to find structural problems. Never raises."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.problems: list[str] = []

    def _note(self, msg: str):
        if len(self.problems) < MAX_PROBLEMS and msg not in self.problems:
            self.problems.append(msg)

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text() or ""
        if raw.count('"') % 2 == 1 and "'" not in raw:
            self._note(f"Unbalanced quote inside the <{tag}> start tag.")
        if tag in VOID_TAGS:
            return
        closes = IMPLIED_CLOSE.get(tag)
        if closes and self.stack and self.stack[-1] in closes:
            self.stack.pop()
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):  # <div/>, <br/>
        raw = self.get_starttag_text() or ""
        if raw.count('"') % 2 == 1 and "'" not in raw:
            self._note(f"Unbalanced quote inside the <{tag}> start tag.")

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if tag not in self.stack:
            self._note(f"Stray closing tag </{tag}> with no matching opening tag.")
            return
        while self.stack:
            top = self.stack.pop()
            if top == tag:
                break
            if top not in OPTIONAL_END:
                self._note(f"<{top}> was not closed before </{tag}>.")

    def finish(self):
        for tag in self.stack:
            if tag not in OPTIONAL_END:
                self._note(f"<{tag}> is never closed.")


@dataclass
class ParsedDocument:
    source: str  # text that was analysed (after sanitising / truncation cut / quote repair)
    soup: Optional[BeautifulSoup]
    original: str = ""  # what the user submitted (minus a cut-off tail); evidence is always verbatim from this
    inserted: frozenset = frozenset()  # indexes in ``source`` of characters we inserted while repairing
    kind: str = "unknown"  # document | fragment | plain_text | unknown
    truncated: bool = False
    truncated_note: Optional[str] = None
    problems: list[str] = field(default_factory=list)
    _line_starts: list[int] = field(default_factory=list, repr=False)

    # -- evidence -------------------------------------------------------------
    def _abs_pos(self, el: Tag) -> Optional[int]:
        line, col = getattr(el, "sourceline", None), getattr(el, "sourcepos", None)
        if line is None or col is None or line - 1 >= len(self._line_starts):
            return None
        return self._line_starts[line - 1] + col

    def evidence_for(self, el: Tag, whole_element: bool = True, limit: int = 240) -> str:
        """Text copied verbatim from the submitted HTML (whitespace collapsed)."""
        pos = self._abs_pos(el)
        if pos is None:
            pos = self.source.lower().find("<" + el.name)
        if pos is None or pos < 0:
            return f"<{el.name}>"
        m = _START_TAG_RE.match(self.source, pos)
        end = m.end() if m else min(len(self.source), pos + 120)
        if whole_element and el.name not in VOID_TAGS:
            close = re.compile(r"</\s*" + re.escape(el.name) + r"\s*>", re.I).search(self.source, end)
            if close:
                end = close.end()
        raw = "".join(c for idx, c in enumerate(self.source[pos:end], pos) if idx not in self.inserted)
        snippet = re.sub(r"\s+", " ", raw).strip()
        if len(snippet) > limit:
            snippet = snippet[:limit].rstrip() + "…"
        return snippet or f"<{el.name}>"


def _line_starts(text: str) -> list[int]:
    starts, idx = [0], 0
    while True:
        idx = text.find("\n", idx)
        if idx == -1:
            return starts
        idx += 1
        starts.append(idx)


def _recover_truncation(text: str) -> tuple[str, bool, Optional[str]]:
    """If the input ends in the middle of a tag or comment, cut that tail off."""
    last_comment = text.rfind("<!--")
    if last_comment != -1 and "-->" not in text[last_comment:]:
        return text[:last_comment], True, "The input ends inside an unfinished HTML comment."
    last_lt = text.rfind("<")
    if last_lt != -1 and ">" not in text[last_lt:] and re.match(r"</?[A-Za-z!]", text[last_lt:last_lt + 3]):
        tail = re.sub(r"\s+", " ", text[last_lt:])[:60]
        return text[:last_lt], True, f"The input is cut off in the middle of a tag ({tail!r}); that tag was not analysed."
    return text, False, None


_SIMPLE_TAG_RE = re.compile(r"<[A-Za-z][^<>]*>")


def _repair_quotes(text: str) -> tuple[str, frozenset, list[str]]:
    """Close an unterminated double quote in a start tag (``alt="x>``) so the rest of the
    document is not swallowed by the parser. Returns (text, inserted_indexes, problems)."""
    out, inserted, problems, last = [], [], [], 0
    shift = 0
    for m in _SIMPLE_TAG_RE.finditer(text):
        tag = m.group(0)
        if tag.count('"') % 2 == 1 and "'" not in tag:
            name = re.match(r"<([A-Za-z][\w:-]*)", tag).group(1).lower()
            if len(problems) < MAX_PROBLEMS:
                problems.append(f"Unbalanced quote inside the <{name}> start tag (a closing quote was assumed so the rest could be analysed).")
            cut = m.end() - 1 + (-1 if tag.endswith("/>") else 0)
            out.append(text[last:cut])
            inserted.append(sum(len(x) for x in out))
            out.append('"')
            last = cut
    out.append(text[last:])
    return "".join(out), frozenset(inserted), problems


def parse_html(sanitized: str) -> ParsedDocument:
    """Parse already-sanitised text. Never raises for bad HTML; returns problems instead."""
    original, truncated, note = _recover_truncation(sanitized)
    source, inserted, quote_problems = _repair_quotes(original)

    checker = _StructureChecker()
    try:
        checker.feed(source)
        checker.close()
        checker.finish()
    except Exception:  # the stdlib parser is tolerant, but never let it crash us
        checker.problems.append("The structure checker could not finish; structure problems may be missed.")

    soup = None
    try:
        soup = BeautifulSoup(source, "html.parser")
    except Exception:
        # second strategy: drop scripts/styles/comments and retry
        try:
            cleaned = re.sub(r"<(script|style)\b.*?</\1\s*>|<!--.*?-->", "", source, flags=re.I | re.S)
            soup = BeautifulSoup(cleaned, "html.parser")
            source = cleaned
            checker.problems.append("Scripts, styles and comments were removed so the rest could be parsed.")
        except Exception:
            soup = None

    problems = list(quote_problems)
    for p in checker.problems:
        if not p.startswith("Unbalanced quote") and len(problems) < MAX_PROBLEMS:
            problems.append(p)
    doc = ParsedDocument(source=source, soup=soup, original=original, inserted=inserted, truncated=truncated,
                         truncated_note=note, problems=problems, _line_starts=_line_starts(source))
    if soup is None:
        doc.kind = "unknown"
    elif soup.find(True) is None:
        doc.kind = "plain_text"
    elif soup.find(["html", "head", "body"]) or re.search(r"<!doctype", source, re.I):
        doc.kind = "document"
    else:
        doc.kind = "fragment"
    return doc
