"""SQLite storage for the anointment table.

The database is a cache of the wiki page, so every refresh replaces its full
contents inside a single transaction.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.environ.get("DB_PATH", "/data/anointments.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS oils (
    name TEXT PRIMARY KEY,
    rank INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS anointments (
    id       INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    oil1     TEXT NOT NULL,
    oil2     TEXT NOT NULL,
    oil3     TEXT NOT NULL,
    notable  TEXT NOT NULL,
    stats    TEXT NOT NULL  -- JSON array of lines
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    target = path or DB_PATH
    directory = os.path.dirname(target)
    if directory:
        os.makedirs(directory, exist_ok=True)
    connection = sqlite3.connect(target, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(SCHEMA)
    return connection


def replace_all(
    connection: sqlite3.Connection,
    oils: list[dict],
    anointments: list[dict],
    source: str,
    updated_at: str | None = None,
) -> None:
    """Swaps in a whole dataset.

    ``updated_at`` defaults to now; seeding passes the moment the seed file was
    generated instead, so a container built weeks ago refreshes on first boot.
    """
    stamp = updated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection:
        connection.execute("DELETE FROM oils")
        connection.execute("DELETE FROM anointments")
        connection.executemany(
            "INSERT INTO oils (name, rank) VALUES (?, ?)",
            [(oil["name"], oil["rank"]) for oil in oils],
        )
        connection.executemany(
            "INSERT INTO anointments (category, oil1, oil2, oil3, notable, stats)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    row["category"],
                    row["oils"][0],
                    row["oils"][1],
                    row["oils"][2],
                    row["notable"],
                    json.dumps(row["stats"], ensure_ascii=False),
                )
                for row in anointments
            ],
        )
        connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [
                ("updated_at", stamp),
                ("source", source),
            ],
        )


def read_all(connection: sqlite3.Connection) -> dict:
    meta = {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM meta")}
    oils = [
        {"name": row["name"], "rank": row["rank"]}
        for row in connection.execute("SELECT name, rank FROM oils ORDER BY rank")
    ]
    anointments = [
        {
            "category": row["category"],
            "oils": [row["oil1"], row["oil2"], row["oil3"]],
            "notable": row["notable"],
            "stats": json.loads(row["stats"]),
        }
        for row in connection.execute(
            "SELECT category, oil1, oil2, oil3, notable, stats FROM anointments ORDER BY notable"
        )
    ]
    return {
        "updated_at": meta.get("updated_at"),
        "source": meta.get("source"),
        "oils": oils,
        "anointments": anointments,
    }


def count(connection: sqlite3.Connection) -> int:
    return connection.execute("SELECT COUNT(*) FROM anointments").fetchone()[0]
