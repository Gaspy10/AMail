"""Encrypted SQLite storage (SQLCipher): emails, keyword index (FTS5), embeddings (sqlite-vec).

The whole file is encrypted, including descriptions, the keyword index and the vectors.
Where the key comes from, first match wins:
  1. AMAIL_DB_KEY, if set.
  2. Split key, if KEY_PART_FILE is set (meant for a NAS): the key is derived from a half
     stored in that file and a half only the owner has. Neither half opens the database
     alone. The owner's half is given after every start and is kept only in memory.
  3. The OS credential store, where a random key is created the first time.
"""
import getpass
import hashlib
import os
import re
import secrets
import sys

import sqlite_vec
from sqlcipher3 import dbapi2 as sqlite3

from . import config

_KEY_NAME = "DB_KEY"

OWNER_HALF_WORDS = 5
INTERACTIVE = True         # the bot sets this to False: it must never prompt on a terminal
_session_key: str | None = None


class Locked(RuntimeError):
    """Split-key mode and the owner's half has not been given yet."""


class WrongKey(RuntimeError):
    pass


def split_mode() -> bool:
    return bool(config.KEY_PART_FILE)


def is_locked() -> bool:
    return split_mode() and _session_key is None and not os.environ.get("AMAIL_DB_KEY", "").strip()


def split_init() -> str:
    """Create the stored half and return the owner's half (shown once, never stored)."""
    if os.path.exists(config.KEY_PART_FILE):
        raise RuntimeError(f"{config.KEY_PART_FILE} already exists; refusing to replace it.")
    if os.path.exists(config.DB_PATH):
        raise RuntimeError(f"{config.DB_PATH} already exists and uses another key. "
                           "Use a new DB_PATH or delete it first.")
    os.makedirs(os.path.dirname(config.KEY_PART_FILE) or ".", exist_ok=True)
    fd = os.open(config.KEY_PART_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(secrets.token_bytes(32))
    # Five words drawn at random from the EFF large wordlist (7776 words, CC BY 3.0 US,
    # eff.org/dice): about 64 bits, easy to remember and to type on a phone.
    with open(os.path.join(os.path.dirname(__file__), "wordlist.txt"), encoding="ascii") as f:
        words = f.read().split()
    return " ".join(secrets.choice(words) for _ in range(OWNER_HALF_WORDS))


def _derive(owner_half: str) -> str:
    # Case, spacing and punctuation don't matter: "Crisp Otter" == "crisp-otter".
    owner_half = re.sub(r"[^a-z0-9]", "", owner_half.lower())
    if not owner_half:
        raise WrongKey("Empty key half.")
    with open(config.KEY_PART_FILE, "rb") as f:
        stored_half = f.read()
    # scrypt is deliberately slow and memory-hungry (128 MB per guess), so guessing the
    # owner's words is expensive even for someone who has the stored half and the database.
    return hashlib.scrypt(owner_half.encode(), salt=stored_half,
                          n=2 ** 17, r=8, p=1, dklen=32, maxmem=2 ** 28).hex()


def unlock(owner_half: str) -> None:
    """Split-key mode: combine the halves and keep the key in memory for this process."""
    global _session_key
    key = _derive(owner_half)
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)        # a first unlock creates the database
    try:
        _unlock(con, key)
    except RuntimeError:
        raise WrongKey("That key half does not open the database.") from None
    con.execute("CREATE TABLE IF NOT EXISTS secrets (name TEXT PRIMARY KEY, value TEXT)")
    con.commit()
    con.close()
    _session_key = key


def lock() -> None:
    global _session_key
    _session_key = None


def get_secret(con, name: str) -> str:
    row = con.execute("SELECT value FROM secrets WHERE name = ?", (name,)).fetchone()
    return row[0] if row else ""


def set_secret(con, name: str, value: str) -> None:
    con.execute("INSERT OR REPLACE INTO secrets (name, value) VALUES (?, ?)", (name, value))
    con.commit()


def _key(creating: bool) -> str:
    key = os.environ.get("AMAIL_DB_KEY", "").strip()
    if key:
        return key
    if split_mode():
        if _session_key is None:
            if not (INTERACTIVE and sys.stdin and sys.stdin.isatty()):
                raise Locked("The database is locked. Send /unlock <your key half> to the bot.")
            unlock(getpass.getpass("Your key half: "))
        return _session_key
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
    con.execute("PRAGMA cipher_log_level = NONE")   # a wrong key is reported by us, not logged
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
CREATE TABLE IF NOT EXISTS secrets (name TEXT PRIMARY KEY, value TEXT);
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
