"""Scrapes the anointment tables from the PoE wiki.

The source page renders three ``wikitable`` tables (anointment-exclusive
passives, anointment-exclusive keystones, passive tree notables); every data
row has the same shape: three oil cells, a notable cell and a stats cell.
"""

from __future__ import annotations

import html
import json
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser

PAGE_TITLE = "List_of_passive_skill_anointments"
SOURCE_URL = f"https://www.poewiki.net/wiki/{PAGE_TITLE}"
API_URL = "https://www.poewiki.net/w/api.php"

# The wiki asks scrapers to identify themselves. Override WIKI_USER_AGENT to put
# your own contact in the header when you run this yourself.
USER_AGENT = os.environ.get(
    "WIKI_USER_AGENT",
    "poe-anoint-helper/1.0 (+https://github.com/Anemun/poe-anoint-helper)",
)

# Headings are used as the category label; anything we do not recognise keeps
# the heading text as-is.
CATEGORY_BY_HEADING = {
    "Anointment-exclusive passive skills": "exclusive",
    "Anointment-exclusive keystones": "keystone",
    "Passive skill tree notables": "notable",
}


@dataclass
class Cell:
    text: str = ""
    link_text: str = ""  # visible text of the cell's first link
    link_title: str = ""
    sort_value: str = ""

    def name(self) -> str:
        """The cell's entity name.

        Prefers the first link's visible text: the ``title`` attribute carries
        MediaWiki's "(page does not exist)" suffix on red links, and the flat
        cell text can pick up the alt text of a broken icon image.
        """
        if self.link_text:
            return self.link_text
        if self.link_title:
            return re.sub(r"\s*\(page does not exist\)$", "", self.link_title)
        return self.text.split("\n")[0].strip()


@dataclass
class Row:
    heading: str
    cells: list[Cell] = field(default_factory=list)


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[Row] = []
        self._heading = ""
        self._heading_buf: list[str] | None = None
        self._table_depth = 0  # >0 while inside a wikitable
        self._nested_depth = 0  # tables nested inside a wikitable cell
        self._row: Row | None = None
        self._cell: Cell | None = None
        self._anchor_depth = 0  # >0 while inside the cell's first <a>
        self._anchor_done = False

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _attr(attrs, name):
        for key, value in attrs:
            if key == name:
                return value or ""
        return ""

    # -- HTMLParser API ------------------------------------------------
    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3", "h4", "h5"):
            self._heading_buf = []
            return

        if tag == "table":
            if self._table_depth:
                self._nested_depth += 1
            elif "wikitable" in self._attr(attrs, "class").split():
                self._table_depth = 1
            return

        if not self._table_depth or self._nested_depth:
            return

        if tag == "tr":
            self._row = Row(heading=self._heading)
        elif tag in ("td", "th"):
            self._cell = Cell(sort_value=self._attr(attrs, "data-sort-value"))
            self._anchor_depth = 0
            self._anchor_done = False
        elif tag == "br" and self._cell is not None:
            self._cell.text += "\n"
        elif tag == "a" and self._cell is not None:
            if self._anchor_depth:
                self._anchor_depth += 1
            elif not self._anchor_done:
                self._cell.link_title = html.unescape(self._attr(attrs, "title"))
                self._anchor_depth = 1

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4", "h5"):
            if self._heading_buf is not None:
                heading = re.sub(r"\s+", " ", "".join(self._heading_buf)).strip()
                # MediaWiki appends an "[edit]" affordance to section headings.
                self._heading = re.sub(r"\s*\[\s*edit\s*\]\s*$", "", heading)
                self._heading_buf = None
            return

        if tag == "table":
            if self._nested_depth:
                self._nested_depth -= 1
            else:
                self._table_depth = 0
            return

        if not self._table_depth or self._nested_depth:
            return

        if tag == "a" and self._anchor_depth:
            self._anchor_depth -= 1
            if not self._anchor_depth:
                self._anchor_done = True
                if self._cell is not None:
                    self._cell.link_text = self._cell.link_text.strip()
            return

        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._cell.text = self._cell.text.strip()
            self._row.cells.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._heading_buf is not None:
            self._heading_buf.append(data)
        if self._cell is not None:
            self._cell.text += data
            if self._anchor_depth:
                self._cell.link_text += data


def fetch_html(url: str = SOURCE_URL, timeout: int = 60) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def page_revision(title: str = PAGE_TITLE, timeout: int = 30) -> dict:
    """The source page's current revision, straight from the MediaWiki API.

    Returns ``{"page_id", "revision_id", "last_modified"}``. This is a few
    hundred bytes against ~1 MB for the page itself, which is the point: the
    update bot polls this to decide whether a scrape is needed at all.
    """
    query = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "revisions",
            "titles": title,
            "rvprop": "ids|timestamp",
            "format": "json",
            "formatversion": "1",
        }
    )
    request = urllib.request.Request(
        f"{API_URL}?{query}", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    pages = payload.get("query", {}).get("pages", {})
    # A missing page comes back under the key "-1" with no revisions.
    for page_id, page in pages.items():
        revisions = page.get("revisions") or []
        if revisions:
            return {
                "page_id": int(page_id),
                "revision_id": revisions[0]["revid"],
                "last_modified": revisions[0]["timestamp"],
            }
    raise ValueError(f"the API reports no revision for {title!r}")


def parse(page_html: str, min_records: int = 300) -> list[dict]:
    """Turns the page HTML into anointment records.

    Raises ValueError when the page no longer looks like what we expect, so a
    silently empty refresh can never wipe a good database.
    """
    parser = _TableParser()
    parser.feed(page_html)

    records: list[dict] = []
    for row in parser.rows:
        cells = row.cells
        if len(cells) != 5:
            continue
        oils = [c.name() for c in cells[:3]]
        if not all(oil.endswith(" Oil") for oil in oils):
            continue
        notable = cells[3].name()
        stats = [line.strip() for line in cells[4].text.split("\n") if line.strip()]
        if not notable or not stats:
            continue
        records.append(
            {
                "category": CATEGORY_BY_HEADING.get(row.heading, row.heading),
                "oils": oils,
                "oil_ranks": [c.sort_value for c in cells[:3]],
                "notable": notable,
                "stats": stats,
            }
        )

    if len(records) < min_records:
        raise ValueError(f"page yielded only {len(records)} anointments, refusing it")
    return records


def oils_from(records: list[dict], min_oils: int = 10) -> list[dict]:
    """Distinct oils ordered from the most common to the rarest.

    The wiki's ``data-sort-value`` is the oil's tier, which runs from 1 (Clear)
    to 13 (Golden) in drop-level order. Special oils — Prismatic — carry tier 0,
    so they are re-ranked past the last tier instead of sorting to the front:
    Prismatic drops at the same level as Golden, not before Clear.
    """
    tiers: dict[str, int] = {}
    for record in records:
        for name, tier in zip(record["oils"], record["oil_ranks"]):
            if tier.isdigit():
                tiers.setdefault(name, int(tier))
    if len(tiers) < min_oils:
        raise ValueError(f"only {len(tiers)} oils found, refusing the page")

    ranks: dict[str, int] = {}
    last = max(tiers.values())
    for name, tier in sorted(tiers.items()):  # by name, so ties stay stable
        if tier:
            ranks[name] = tier
        else:
            last += 1
            ranks[name] = last
    return [
        {"name": name, "rank": rank}
        for name, rank in sorted(ranks.items(), key=lambda item: item[1])
    ]


def scrape(url: str = SOURCE_URL) -> tuple[list[dict], list[dict]]:
    records = parse(fetch_html(url))
    return oils_from(records), records
