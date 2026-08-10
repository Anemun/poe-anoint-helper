"""Tiny JSON API in front of the scraped anointment table."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, Response, jsonify, request

import db
import scraper

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("anoint")

SEED_PATH = os.environ.get(
    "SEED_PATH",
    # The published site data doubles as this container's seed, so there is one
    # copy of the dataset in the repository instead of two that can drift.
    os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs", "data", "anointments.json"),
)
REFRESH_INTERVAL = timedelta(hours=float(os.environ.get("REFRESH_INTERVAL_HOURS", "24")))
CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", "3600"))

app = Flask(__name__)
connection = db.connect()

_lock = threading.Lock()
_cache: dict = {"body": b"", "etag": ""}


def _rebuild_cache() -> None:
    payload = db.read_all(connection)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    with _lock:
        _cache["body"] = body
        _cache["etag"] = '"%s"' % hashlib.sha256(body).hexdigest()[:32]


def _parse_stamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _stored_stamp() -> datetime | None:
    row = connection.execute("SELECT value FROM meta WHERE key='updated_at'").fetchone()
    return _parse_stamp(row[0] if row else None)


def _seed_if_newer() -> None:
    """Applies the image's seed unless the database already holds something newer.

    The database is a bind mount that outlives the container, so a release that
    changes how the data is derived — the oil order, say — would otherwise not
    reach the site until the next scheduled scrape.
    """
    try:
        with open(SEED_PATH, encoding="utf-8") as handle:
            seed = json.load(handle)
    except OSError as error:
        log.warning("no seed data available: %s", error)
        return

    if db.count(connection):
        stored = _stored_stamp()
        seed_stamp = _parse_stamp(seed.get("updated_at"))
        # An undated seed says nothing about which side is fresher, so the
        # scraped data in the database wins.
        if seed_stamp is None or (stored is not None and stored >= seed_stamp):
            return

    db.replace_all(
        connection,
        seed["oils"],
        seed["anointments"],
        seed.get("source", scraper.SOURCE_URL),
        updated_at=seed.get("updated_at"),
    )
    log.info("seeded %d anointments from %s", len(seed["anointments"]), SEED_PATH)


def _is_stale() -> bool:
    updated_at = _stored_stamp()
    if updated_at is None:
        return True
    return datetime.now(timezone.utc) - updated_at >= REFRESH_INTERVAL


def refresh() -> int:
    """Re-scrapes the wiki and replaces the table. Returns the row count."""
    oils, anointments = scraper.scrape()
    db.replace_all(connection, oils, anointments, scraper.SOURCE_URL)
    _rebuild_cache()
    log.info("refreshed: %d oils, %d anointments", len(oils), len(anointments))
    return len(anointments)


def _refresh_loop() -> None:
    while True:
        try:
            if _is_stale():
                refresh()
        except Exception as error:  # a failed scrape must never kill the loop
            log.warning("refresh failed, keeping previous data: %s", error)
        time.sleep(CHECK_INTERVAL_SECONDS)


@app.get("/api/anointments")
def anointments() -> Response:
    with _lock:
        body, etag = _cache["body"], _cache["etag"]
    if request.headers.get("If-None-Match") == etag:
        return Response(status=304, headers={"ETag": etag})
    return Response(
        body,
        mimetype="application/json",
        headers={"ETag": etag, "Cache-Control": "public, max-age=600"},
    )


@app.get("/api/health")
def health():
    row = connection.execute("SELECT value FROM meta WHERE key='updated_at'").fetchone()
    return jsonify({"ok": True, "anointments": db.count(connection), "updated_at": row[0] if row else None})


def bootstrap() -> None:
    _seed_if_newer()
    _rebuild_cache()
    if os.environ.get("DISABLE_REFRESH") != "1":
        threading.Thread(target=_refresh_loop, name="refresh", daemon=True).start()


bootstrap()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
