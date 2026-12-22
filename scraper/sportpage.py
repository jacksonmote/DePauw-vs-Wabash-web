"""
A page per sport: the groundwork. No such page is built yet; nothing here changes a page the site publishes.

A sport's page will live in a folder named by the sport's key in sources.json (football/, mens-basketball/). That
folder must never be one the site already publishes, or it would replace a page, so the build stops on such a key.

  path           where a sport's page lives, relative to the site root
  RESERVED       the names the site already publishes at its top level, which a sport key may never take
  check          stops the build (ReservedPath) when a sport key is one of them
  title          the page's <title>: "DePauw vs. Wabash Football: All-Time Record"
  description    the page's meta description, worked out from the sport's record and games

Imported by render.py; imports only facts, never render.
"""

from __future__ import annotations

import facts

# Every folder at the top level of the built site, and every page there by its name without ".html" (GitHub Pages
# also serves index.html at /index and 404.html at /404). A sport key holds only lower-case letters, digits and
# hyphens (render.KEY_RE), so it can never equal a file name with a dot in it. tests/test_sportpage.py builds the
# whole site and fails unless this is exactly that list: a new top-level page or folder is added here.
RESERVED = frozenset({
    "404", "accessibility", "alumni", "bell-heist", "data", "fonts", "heist-details", "how-it-works", "index",
    "monon-bell", "privacy",
})

TITLE = "DePauw vs. Wabash {name}: All-Time Record"      # the pattern the maintainer approved (2026-11-23)
TITLE_MAX = 70               # html-validate's long-title rule, which the repo's configuration keeps on
DESCRIPTION_MAX = 155        # longer and a search result cuts it off


class ReservedPath(ValueError):
    """A sport key that is a name the site already publishes at its top level."""


def path(key: str) -> str:
    """Where a sport's page lives, relative to the site root: "football/"."""
    return f"{key}/"


def check(keys) -> None:
    """Raises ReservedPath when a sport key is a top-level name the site already publishes. render.build calls it
    before it writes anything, so the site that is already built stays as it is."""
    taken = sorted(key for key in keys if key in RESERVED)
    if taken:
        raise ReservedPath(
            f"sport key {', '.join(repr(key) for key in taken)} is a name the site already publishes at its top "
            f"level; a sport's page at /{path(taken[0])} would replace it. Use another key in scraper/sources.json.")


def title(name: str) -> str:
    """The page's <title>, from the sport's name as the data spells it ("Men's Basketball")."""
    return TITLE.format(name=name)


def lead_sentence(record: dict) -> str:
    """"Wabash leads by 3 wins.", "DePauw leads by 1 win." or "The series is even."."""
    lead = record["depauw_wins"] - record["wabash_wins"]
    if not lead:
        return "The series is even."
    return f'{"DePauw" if lead > 0 else "Wabash"} leads by {abs(lead):,} {"win" if abs(lead) == 1 else "wins"}.'


def description(s: dict, words: tuple = ("game", "games")) -> str:
    """The page's meta description, every number from the sport's entry in series.json (`s`): "DePauw 60, Wabash 63,
    9 ties in 132 games of football since 1890. Wabash leads by 3 wins. Every game by decade, from both schools’
    records." `words` is what the sport plays, one and many ("meet", "meets"). At most DESCRIPTION_MAX characters:
    a sentence that would not fit is left off, the last one first."""
    record, games = s["record"], s["games"]
    ties = record["ties"]
    counts = f'DePauw {record["depauw_wins"]:,}, Wabash {record["wabash_wins"]:,}'
    if ties:
        counts += f', {ties:,} {"tie" if ties == 1 else "ties"}'
    played = f'{len(games):,} {words[0] if len(games) == 1 else words[1]}'
    sentences = [f'{counts} in {played} of {s["name"].lower()} since {facts.game_year(games[0])}.',
                 lead_sentence(record),
                 f'Every {words[0]} by decade' + (", from both schools’ records." if s.get("sources") else ".")]
    while len(sentences) > 1 and len(" ".join(sentences)) > DESCRIPTION_MAX:
        sentences.pop()
    return " ".join(sentences)
