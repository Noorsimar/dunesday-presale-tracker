"""SQLite storage. One row per showing, one row per (showing, capture)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Iterable

from .models import SeatSnapshot, Showing

SNAPSHOTS_DDL = """
CREATE TABLE IF NOT EXISTS snapshots (
    chain TEXT NOT NULL,
    showing_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    seats_total INTEGER,              -- NULL only for sold-out with unknown capacity
    seats_sold INTEGER,
    price_min REAL,
    price_max REAL,
    currency TEXT,
    extra TEXT,
    sold_out INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chain, showing_id, captured_at),
    FOREIGN KEY (chain, showing_id) REFERENCES showings (chain, showing_id)
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS theaters (
    chain TEXT NOT NULL,
    theater_id TEXT NOT NULL,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    country TEXT NOT NULL,
    PRIMARY KEY (chain, theater_id)
);
CREATE TABLE IF NOT EXISTS showings (
    chain TEXT NOT NULL,
    showing_id TEXT NOT NULL,
    theater_id TEXT NOT NULL,
    film TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    fmt TEXT NOT NULL,
    first_seen TEXT NOT NULL DEFAULT (datetime('now')),
    status TEXT,
    PRIMARY KEY (chain, showing_id)
);
""" + SNAPSHOTS_DDL

SNAPSHOT_COLS = ("chain, showing_id, captured_at, seats_total, seats_sold, "
                 "price_min, price_max, currency, extra, sold_out")


def _migrate(conn: sqlite3.Connection) -> None:
    """Bring databases created before sold-out support up to the current schema."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(showings)")}
    if "status" not in cols:
        conn.execute("ALTER TABLE showings ADD COLUMN status TEXT")
    info = {r[1]: r for r in conn.execute("PRAGMA table_info(snapshots)")}
    # Old snapshots table: seats_total NOT NULL and no sold_out column. SQLite
    # can't drop a NOT NULL constraint in place, so rebuild the table.
    if "sold_out" not in info or info["seats_total"][3]:
        old = ", ".join(c for c in SNAPSHOT_COLS.split(", ") if c in info)
        conn.commit()
        conn.executescript(
            "BEGIN;\n"
            "ALTER TABLE snapshots RENAME TO snapshots_old;\n"
            f"{SNAPSHOTS_DDL}\n"
            f"INSERT INTO snapshots ({old}) SELECT {old} FROM snapshots_old;\n"
            "DROP TABLE snapshots_old;\n"
            "COMMIT;\n"
        )
    conn.commit()


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def upsert_theaters(conn: sqlite3.Connection, theaters: Iterable) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO theaters VALUES (?, ?, ?, ?, ?)",
        [(t.chain, t.theater_id, t.name, t.city, t.country) for t in theaters],
    )
    conn.commit()


def upsert_showings(conn: sqlite3.Connection, showings: Iterable[Showing]) -> int:
    rows = [(s.chain, s.showing_id, s.theater_id, s.film, s.starts_at, s.fmt, s.status) for s in showings]
    conn.executemany(
        """INSERT INTO showings (chain, showing_id, theater_id, film, starts_at, fmt, status)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (chain, showing_id) DO UPDATE SET
               starts_at = excluded.starts_at, fmt = excluded.fmt,
               status = COALESCE(excluded.status, showings.status)""",
        rows,
    )
    conn.commit()
    return len(rows)


def load_showings(conn: sqlite3.Connection, chain: str | None = None) -> list[Showing]:
    sql = "SELECT chain, theater_id, film, showing_id, starts_at, fmt, status FROM showings"
    args: tuple = ()
    if chain:
        sql += " WHERE chain = ?"
        args = (chain,)
    return [Showing(*row) for row in conn.execute(sql, args)]


def insert_snapshot(conn: sqlite3.Connection, snap: SeatSnapshot) -> None:
    s = snap.showing
    conn.execute(
        f"INSERT OR REPLACE INTO snapshots ({SNAPSHOT_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            s.chain, s.showing_id, snap.captured_at, snap.seats_total, snap.seats_sold,
            snap.price_min, snap.price_max, snap.currency,
            json.dumps(snap.extra) if snap.extra else None, int(snap.sold_out),
        ),
    )
    conn.commit()


def last_capacity(conn: sqlite3.Connection, chain: str, showing_id: str) -> int | None:
    """seats_total from the most recent snapshot of this showing that has one."""
    row = conn.execute(
        """SELECT seats_total FROM snapshots
           WHERE chain = ? AND showing_id = ? AND seats_total IS NOT NULL
           ORDER BY captured_at DESC LIMIT 1""",
        (chain, showing_id),
    ).fetchone()
    return row[0] if row else None


JOINED_QUERY = """
SELECT sn.chain, sn.showing_id, sh.theater_id, t.name AS theater_name, t.city, t.country,
       sh.film, sh.starts_at, sh.fmt, sn.captured_at, sn.seats_total, sn.seats_sold,
       sn.price_min, sn.price_max, sn.currency, sn.sold_out
FROM snapshots sn
JOIN showings sh USING (chain, showing_id)
LEFT JOIN theaters t ON t.chain = sh.chain AND t.theater_id = sh.theater_id
"""
