#!/usr/bin/env python3
"""Regenerates the published site data from the live wiki page.

Writes two files under ``docs/data/``:

``anointments.json``
    Everything the page renders. Served straight off GitHub Pages.
``version.json``
    A few hundred bytes of metadata about that file: when it was built and which
    wiki revision it came from. The revision is kept out of ``anointments.json``
    on purpose — a null edit on the wiki bumps the revision without changing any
    anointment, and only the small file should churn for that.

The update bot exists because of the split. It fetches ``version.json`` from the
last commit on GitHub and asks the MediaWiki API for the page's current
revision; only when the two disagree does it run this script and commit the
result. See the "Update bot" section of the README for the contract.

``updated_at`` moves only when the data itself changes, so a run against an
unchanged wiki page leaves both files byte-identical and the bot has nothing to
commit.

Exit codes: 0 wrote or confirmed the data, 1 refused it (see MIN_* below).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

import scraper  # noqa: E402

DATA_DIR = os.path.join(ROOT, "docs", "data")
DATA_PATH = os.path.join(DATA_DIR, "anointments.json")
VERSION_PATH = os.path.join(DATA_DIR, "version.json")

# A page that parses but yields far too little is a broken page, not a small
# one: publishing it would blank the site. scraper.parse() and oils_from() hold
# the same floors, these are the belt to their braces.
MIN_ANOINTMENTS = 400
MIN_OILS = 14


def content_of(payload: dict) -> tuple:
    """The parts of a payload that decide whether it counts as new data.

    Deliberately excludes ``updated_at`` and the wiki revision: a null edit on
    the wiki bumps the revision without changing a single anointment, and
    rewriting the timestamp for that would put an empty commit in the history
    every time the bot runs.
    """
    return (payload.get("oils"), payload.get("anointments"))


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def write(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def main() -> int:
    oils, anointments = scraper.scrape()
    for record in anointments:
        record.pop("oil_ranks", None)  # a parsing detail, not site data

    if len(anointments) < MIN_ANOINTMENTS or len(oils) < MIN_OILS:
        print(
            f"refusing the scrape: {len(anointments)} anointments, {len(oils)} oils"
            f" (need {MIN_ANOINTMENTS} and {MIN_OILS})",
            file=sys.stderr,
        )
        return 1

    # Non-fatal: without it the bot cannot poll cheaply and falls back to
    # comparing the scraped data, which still works.
    try:
        revision = scraper.page_revision()
    except Exception as error:  # noqa: BLE001 - any failure here is survivable
        print(f"could not read the page revision: {error}", file=sys.stderr)
        revision = None

    previous = load(DATA_PATH)
    payload = {
        "updated_at": previous.get("updated_at"),
        "source": scraper.SOURCE_URL,
        "oils": oils,
        "anointments": anointments,
    }

    changed = content_of(previous) != content_of(payload)
    if changed or not payload["updated_at"]:
        payload["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    os.makedirs(DATA_DIR, exist_ok=True)
    write(DATA_PATH, payload)
    write(
        VERSION_PATH,
        {
            "updated_at": payload["updated_at"],
            "source": payload["source"],
            "source_revision": revision,
            "counts": {"oils": len(oils), "anointments": len(anointments)},
        },
    )

    print(
        f"{'changed' if changed else 'unchanged'}:"
        f" {len(anointments)} anointments, {len(oils)} oils"
        f" (revision {revision['revision_id'] if revision else '?'})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
