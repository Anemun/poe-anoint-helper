#!/usr/bin/env python3
"""Downloads the oil inventory icons from the wiki into docs/img/oils/.

The icons are committed, because GitHub Pages serves docs/ as it stands and has
no build step to fetch them. Run this by hand when the wiki gains an oil; the
set of icons follows the oils in docs/data/anointments.json, so it matches the
list the site renders.

A missing icon is not fatal — the page falls back to a coloured disc for any
oil whose file is absent.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

import scraper  # noqa: E402

DATA_PATH = os.path.join(ROOT, "docs", "data", "anointments.json")
OUTPUT_DIR = os.path.join(ROOT, "docs", "img", "oils")
WIKI_ORIGIN = "https://www.poewiki.net"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def slug(oil_name: str) -> str:
    """``'Clear Oil'`` -> ``'clear-oil'``, matching ``oilSlug()`` in app.js."""
    return oil_name.strip().lower().replace(" ", "-")


def icon_path(page_html: str, oil_name: str) -> str | None:
    """The full-size icon URL for one oil, or None if the page has no image.

    The closing quote keeps the match off the thumbnails, which repeat the file
    name as a path segment (``…/Clear_Oil_inventory_icon.png/16px-….png``).
    """
    file_name = re.escape(oil_name.replace(" ", "_") + "_inventory_icon.png")
    match = re.search(rf'src="(/images/[^"]*/{file_name})"', page_html)
    return match.group(1) if match else None


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": scraper.USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def write_if_changed(target: str, data: bytes) -> None:
    if os.path.exists(target):
        with open(target, "rb") as handle:
            if handle.read() == data:
                return
    with open(target, "wb") as handle:
        handle.write(data)


def main() -> int:
    with open(DATA_PATH, encoding="utf-8") as handle:
        oils = [oil["name"] for oil in json.load(handle)["oils"]]

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    try:
        page_html = scraper.fetch_html()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        print(f"could not read {scraper.SOURCE_URL}: {error}")
        return 1

    written = 0
    missing: list[str] = []
    for name in oils:
        path = icon_path(page_html, name)
        if path is None:
            missing.append(f"{name}: no image on the page")
            continue
        try:
            data = download(WIKI_ORIGIN + path)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            missing.append(f"{name}: {error}")
            continue
        if not data.startswith(PNG_MAGIC):
            missing.append(f"{name}: {path} is not a PNG")
            continue
        write_if_changed(os.path.join(OUTPUT_DIR, slug(name) + ".png"), data)
        written += 1

    print(f"{OUTPUT_DIR}: {written} of {len(oils)} oil icons")
    for line in missing:
        print(f"  {line}")
    return 0 if written else 1


if __name__ == "__main__":
    raise SystemExit(main())
