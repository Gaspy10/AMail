"""Encrypted SQLite storage (SQLCipher): emails, keyword index (FTS5), embeddings (sqlite-vec).

The whole file is encrypted, including descriptions, the keyword index and the vectors.
The key comes from AMAIL_DB_KEY if set, otherwise from the OS credential store, where a
random one is created the first time a database is made.
"""
import os
import re
import secrets

import sqlite_vec
from sqlcipher3 import dbapi2 as sqlite3

from . import config

_KEY_NAME = "DB_KEY"


def _key(creating: bool) -> str:
    key = os.environ.get("AMAIL_DB_KEY", "").strip()
    if key:
        return key
    try:
        import keyring
        key = keyring.get_password(config.KEYRING_SERVICE, _KEY_NAME)
        if not key and creating:
            key = secrets.token_hex(32)
            keyring.set_password(config.KEYRING_SERVICE, _KEY_NAME, key)
    except Exception:
        key = None
    if not key:
        raise RuntimeError(
            "No database key: set AMAIL_DB_KEY, or use an OS account with a credential store. "
            "If the key for an existing database is lost, delete the file and sync again."
        )
    return key


def _unlock(con, key: str) -> None:
    if re.fullmatch(r"[0-9a-f]{64}", key):
        con.execute(f"PRAGMA key = \"x'{key}'\"")           # raw 256-bit key
    else:
        con.execute("PRAGMA key = '" + key.replace("'", "''") + "'")   # passphrase
    try:
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError:
        con.close()
        raise RuntimeError(
            f"Cannot open {config.DB_PATH}: wrong key, or the file is not an encrypted database."
        ) from None

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
    id          INTEGER PRIMARY KEY,
    message_id  TEXT UNIQUE NOT NULL,
    in_reply_to TEXT,
    from_name   TEXT,
    from_addr   TEXT,
    to_addrs    TEXT,
    date        TEXT,          -- ISO 8601, UTC
    subject     TEXT,
    body        TEXT,          -- cleaned plain text, quoted history removed
    attachments TEXT,          -- comma separated file names
    description TEXT,          -- written by the LLM; NULL until indexed
    indexed     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chunks (
    id       INTEGER PRIMARY KEY,
    email_id INTEGER NOT NULL REFERENCES emails(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL      -- 'raw' or 'desc'
);
CREATE INDEX IF NOT EXISTS chunks_email ON chunks(email_id);
CREATE VIRTUAL TABLE IF NOT EXISTS emails_fts USING fts5(
    subject, sender, body, description,
    tokenize = "unicode61 remove_diacritics 2"
);
"""


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    key = _key(creating=not os.path.exists(config.DB_PATH))
    con = sqlite3.connect(config.DB_PATH)
    _unlock(con, key)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.executescript(SCHEMA)
    return con


def ensure_vec_table(con: sqlite3.Connection, dim: int) -> None:
    """The vector table is created on first use, sized to the embedding model."""
    con.execute(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks "
        f"USING vec0(embedding float[{dim}] distance_metric=cosine)"
    )


def has_vec_table(con: sqlite3.Connection) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'vec_chunks'"
    ).fetchone() is not None


def add_vector(con: sqlite3.Connection, email_id: int, kind: str, vector: list[float]) -> None:
    ensure_vec_table(con, len(vector))
    cur = con.execute("INSERT INTO chunks (email_id, kind) VALUES (?, ?)", (email_id, kind))
    con.execute(
        "INSERT INTO vec_chunks (rowid, embedding) VALUES (?, ?)",
        (cur.lastrowid, sqlite_vec.serialize_float32(vector)),
    )


def clear_index(con: sqlite3.Connection, email_id: int) -> None:
    if has_vec_table(con):
        con.execute(
            "DELETE FROM vec_chunks WHERE rowid IN (SELECT id FROM chunks WHERE email_id = ?)",
            (email_id,),
        )
    con.execute("DELETE FROM chunks WHERE email_id = ?", (email_id,))
    con.execute("DELETE FROM emails_fts WHERE rowid = ?", (email_id,))


def nearest(con: sqlite3.Connection, vector: list[float], k: int) -> list[tuple[int, float]]:
    """Return (email_id, best cosine distance) ordered by distance."""
    if not has_vec_table(con):
        return []
    rows = con.execute(
        """
        SELECT c.email_id, MIN(v.distance) AS distance
        FROM (SELECT rowid, distance FROM vec_chunks
              WHERE embedding MATCH ? AND k = ?) v
        JOIN chunks c ON c.id = v.rowid
        GROUP BY c.email_id
        ORDER BY distance
        """,
        (sqlite_vec.serialize_float32(vector), k),
    ).fetchall()
    return [(r["email_id"], r["distance"]) for r in rows]


def keyword_search(con: sqlite3.Connection, keywords: list[str], k: int) -> list[int]:
    terms = ['"' + w.replace('"', "") + '"' for w in keywords if w.strip()]
    if not terms:
        return []
    rows = con.execute(
        "SELECT rowid FROM emails_fts WHERE emails_fts MATCH ? ORDER BY rank LIMIT ?",
        (" OR ".join(terms), k),
    ).fetchall()
    return [r["rowid"] for r in rows]
