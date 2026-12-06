"""
Text from someone else's page, made safe to put in a GitHub issue written in Markdown.

A school's history page (a season, a site, a note) or a server's redirect could hold text that GitHub would act on
in an issue: an @mention, a link, an image, an HTML comment. `code` puts such text in a code span, where GitHub
shows it as it is and acts on none of it. `url` writes a web address as a link only when it is plain http(s), and
as a code span otherwise. Control characters and line breaks never reach the issue.

Used by review.py (the data-review issue) and linkcheck.py (the broken-links issue). Standard library only.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse


def clean(text) -> str:
    """The text on one line: control and format characters (line breaks, tabs, direction overrides, zero-width
    marks) become spaces, and runs of spaces become one. None is empty."""
    if text is None:
        return ""
    out = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch for ch in str(text))
    return re.sub(r"\s+", " ", out).strip()


def code(text) -> str:
    """A Markdown code span holding the text exactly (after `clean`). The fence is one backtick longer than the
    longest run inside, so a backtick in the text cannot close it early; a space pads a value that starts or ends
    with a backtick. Empty text gives an empty string."""
    text = clean(text)
    if not text:
        return ""
    fence = "`" * (max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def url(address) -> str:
    """A web address for an issue: a Markdown autolink (<https://...>) when it is http or https, with spaces, angle
    brackets and control characters percent-encoded so the link cannot end early; anything else (another scheme, no
    scheme) as a code span, never a link."""
    address = str(address)
    if urlparse(address).scheme.lower() not in ("http", "https"):
        return code(address)
    return "<" + "".join(_escape(ch) for ch in address) + ">"


def _escape(ch: str) -> str:
    if ch in "<> " or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Zs"):
        return "".join(f"%{b:02X}" for b in ch.encode("utf-8"))
    return ch
