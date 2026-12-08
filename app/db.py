"""SQLite tables. Money columns are integer cents."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS bills (
    id         TEXT PRIMARY KEY,
    title      TEXT    NOT NULL,
    tax_cents  INTEGER NOT NULL CHECK (tax_cents >= 0),
    tip_cents  INTEGER NOT NULL CHECK (tip_cents >= 0),
    status     TEXT    NOT NULL DEFAULT 'open',   -- open -> locked -> settled
    created_at REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id     TEXT    NOT NULL REFERENCES bills (id),
    name        TEXT    NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents > 0)
);

CREATE TABLE IF NOT EXISTS people (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id TEXT NOT NULL REFERENCES bills (id),
    name    TEXT NOT NULL,
    UNIQUE (bill_id, name)                 -- one "Sam" per bill
);

-- Who is paying for which item. Several people can claim the same item.
CREATE TABLE IF NOT EXISTS claims (
    item_id   INTEGER NOT NULL REFERENCES items (id),
    person_id INTEGER NOT NULL REFERENCES people (id),
    PRIMARY KEY (item_id, person_id)
);

-- One payment request per person, created when the bill is locked.
CREATE TABLE IF NOT EXISTS requests (
    id              TEXT PRIMARY KEY,
    bill_id         TEXT    NOT NULL REFERENCES bills (id),
    person_id       INTEGER NOT NULL REFERENCES people (id),
    amount_cents    INTEGER NOT NULL CHECK (amount_cents > 0),
    status          TEXT    NOT NULL DEFAULT 'requested',   -- requested -> paid
    card_last4      TEXT,            -- the full card number is never stored
    idempotency_key TEXT,
    paid_at         REAL,
    UNIQUE (bill_id, person_id)
);
"""


def connect(path: str) -> sqlite3.Connection:
    # isolation_level=None: transactions are started and ended by hand with
    # BEGIN / COMMIT / ROLLBACK, so it's always clear what is atomic.
    conn = sqlite3.connect(path, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(path: str) -> None:
    conn = connect(path)
    conn.executescript(SCHEMA)
    conn.close()
