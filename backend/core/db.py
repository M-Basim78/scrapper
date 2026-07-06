"""SQLite persistence + per-search caching.

Single-user local tool, so a plain sqlite3 connection (one per call, WAL mode)
is more than enough. Everything is keyed off a `searches` row whose signature
is a hash of (state, city, niche). Re-running the same search loads from cache
unless the caller forces a re-scrape.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from typing import Optional

from .models import Business, Contact, Analysis, Lead

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data")
DB_PATH = os.path.join(DATA_DIR, "leads.db")


def _connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS searches (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                signature  TEXT UNIQUE NOT NULL,
                state      TEXT NOT NULL,
                city       TEXT NOT NULL,
                niche      TEXT NOT NULL,
                max_results INTEGER NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS businesses (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                search_id  INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
                name       TEXT NOT NULL,
                address    TEXT,
                phone      TEXT,
                website    TEXT,
                rating     REAL,
                review_count INTEGER,
                review_snippets TEXT,   -- json list
                maps_url   TEXT,
                contact    TEXT,        -- json Contact
                analysis   TEXT         -- json Analysis
            );
            """
        )


def signature(state: str, city: str, niche: str) -> str:
    raw = f"{state.strip().lower()}|{city.strip().lower()}|{niche.strip().lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def find_search(state: str, city: str, niche: str) -> Optional[sqlite3.Row]:
    sig = signature(state, city, niche)
    with _connect() as conn:
        return conn.execute("SELECT * FROM searches WHERE signature=?", (sig,)).fetchone()


def get_search(search_id: int) -> Optional[sqlite3.Row]:
    with _connect() as conn:
        return conn.execute("SELECT * FROM searches WHERE id=?", (search_id,)).fetchone()


def create_or_reset_search(state: str, city: str, niche: str, max_results: int) -> int:
    """Create a search row (or clear its cached businesses) and return its id."""
    sig = signature(state, city, niche)
    now = time.time()
    with _connect() as conn:
        row = conn.execute("SELECT id FROM searches WHERE signature=?", (sig,)).fetchone()
        if row:
            search_id = row["id"]
            conn.execute("DELETE FROM businesses WHERE search_id=?", (search_id,))
            conn.execute(
                "UPDATE searches SET max_results=?, updated_at=? WHERE id=?",
                (max_results, now, search_id),
            )
        else:
            cur = conn.execute(
                "INSERT INTO searches (signature, state, city, niche, max_results, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (sig, state, city, niche, max_results, now, now),
            )
            search_id = cur.lastrowid
        return int(search_id)


def save_business(search_id: int, biz: Business) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO businesses (search_id, name, address, phone, website, rating,"
            " review_count, review_snippets, maps_url) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                search_id,
                biz.name,
                biz.address,
                biz.phone,
                biz.website,
                biz.rating,
                biz.review_count,
                json.dumps(biz.review_snippets),
                biz.maps_url,
            ),
        )
        return int(cur.lastrowid)


def update_business_contact(business_id: int, contact: Contact) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE businesses SET contact=? WHERE id=?",
            (json.dumps(contact.__dict__), business_id),
        )


def update_business_analysis(business_id: int, analysis: Analysis) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE businesses SET analysis=? WHERE id=?",
            (json.dumps(analysis.__dict__), business_id),
        )


def _row_to_lead(row: sqlite3.Row) -> Lead:
    biz = Business(
        name=row["name"],
        address=row["address"] or "",
        phone=row["phone"] or "",
        website=row["website"] or "",
        rating=row["rating"],
        review_count=row["review_count"],
        review_snippets=json.loads(row["review_snippets"] or "[]"),
        maps_url=row["maps_url"] or "",
    )
    contact = Contact(**json.loads(row["contact"])) if row["contact"] else Contact()
    analysis = Analysis(**json.loads(row["analysis"])) if row["analysis"] else Analysis()
    return Lead(business=biz, contact=contact, analysis=analysis)


def get_leads(search_id: int) -> list[Lead]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM businesses WHERE search_id=? ORDER BY id", (search_id,)
        ).fetchall()
    return [_row_to_lead(r) for r in rows]


def get_business_rows(search_id: int) -> list[sqlite3.Row]:
    with _connect() as conn:
        return conn.execute(
            "SELECT * FROM businesses WHERE search_id=? ORDER BY id", (search_id,)
        ).fetchall()
