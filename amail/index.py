"""Indexing: the LLM describes each email, then the description and raw text are embedded."""
import re
import sqlite3
import time

from . import config, db, llm

DESCRIBE_SYSTEM = """You write search descriptions of emails for a personal email search engine.
Always write in English, even when the email is in Czech or another language.
Describe the email in 2-3 sentences: who sent it, \
what it is about, what it asks for or confirms, and what kind of content it holds \
(e.g. invoice, booking confirmation, password or access code, meeting invitation, personal note).
Keep concrete names, places, dates, amounts and product names.
Never copy passwords, PINs, verification codes or other secrets into the description; \
say that the email contains one instead.
Output only the description."""


def _chunks(text: str) -> list[str]:
    out, current = [], ""
    for para in text.split("\n\n"):
        while len(para) > config.CHUNK_CHARS:            # a single huge paragraph
            out.append(para[: config.CHUNK_CHARS])
            para = para[config.CHUNK_CHARS:]
        if len(current) + len(para) > config.CHUNK_CHARS and current:
            out.append(current)
            current = ""
        current = (current + "\n\n" + para).strip()
    if current:
        out.append(current)
    return out[: config.MAX_CHUNKS]


_AFTER_SECRET_WORD = re.compile(
    r"(?i)(?:code|kód|kod|pin|heslo|password|passcode|passwort)\D{0,30}?(\S*\d\S*)"
)


def _secrets(body: str) -> set[str]:
    """Best-effort list of strings in the body that look like passwords or codes."""
    found = set(_AFTER_SECRET_WORD.findall(body))
    for token in body.split():
        kinds = (
            any(c.isalpha() for c in token),
            any(c.isdigit() for c in token),
            any(not c.isalnum() for c in token.strip(".,;:!?()\"'")),
        )
        looks_random = len(token) >= 6 and all(kinds) and "@" not in token and "/" not in token
        if looks_random or (len(body.split()) == 1 and len(token) >= 4):
            found.add(token)
    return {s.strip(".,;:!?()\"'") for s in found} - {""}


def redact(text: str, body: str) -> str:
    """The model is told not to copy secrets; this removes the ones it copies anyway."""
    for secret in sorted(_secrets(body), key=len, reverse=True):
        text = text.replace(secret, "[hidden]")
    return text


def describe(con: sqlite3.Connection, email: sqlite3.Row) -> str:
    parts = [
        f"From: {email['from_name']} <{email['from_addr']}>",
        f"To: {email['to_addrs']}",
        f"Date: {email['date'][:10]}",
        f"Subject: {email['subject']}",
    ]
    if email["attachments"]:
        parts.append(f"Attachments: {email['attachments']}")
    if email["in_reply_to"]:
        parent = con.execute(
            "SELECT from_name, subject, body FROM emails WHERE message_id = ?",
            (email["in_reply_to"],),
        ).fetchone()
        if parent:
            parts.append(
                f"This is a reply to a message from {parent['from_name']} that said: "
                f"{parent['body'][:300]}"
            )
    parts.append("\nBody:\n" + (email["body"][: config.DESCRIBE_BODY_CHARS] or "(empty)"))
    return redact(llm.chat(DESCRIBE_SYSTEM, "\n".join(parts)), email["body"])


def index_email(con: sqlite3.Connection, email: sqlite3.Row) -> None:
    description = describe(con, email)
    header = f"From: {email['from_name']} <{email['from_addr']}>\nSubject: {email['subject']}"
    raw_texts = [f"{header}\n\n{chunk}" for chunk in _chunks(email["body"])] or [header]
    vectors = llm.embed([description] + raw_texts)

    db.clear_index(con, email["id"])
    db.add_vector(con, email["id"], "desc", vectors[0])
    for vector in vectors[1:]:
        db.add_vector(con, email["id"], "raw", vector)
    con.execute(
        "INSERT INTO emails_fts (rowid, subject, sender, body, description) VALUES (?, ?, ?, ?, ?)",
        (
            email["id"],
            email["subject"],
            f"{email['from_name']} {email['from_addr']}",
            f"{email['body']}\n{email['attachments']}",
            description,
        ),
    )
    con.execute(
        "UPDATE emails SET description = ?, indexed = 1 WHERE id = ?",
        (description, email["id"]),
    )
    con.commit()


def index_pending(con: sqlite3.Connection, log=print) -> int:
    pending = con.execute("SELECT * FROM emails WHERE indexed = 0 ORDER BY date").fetchall()
    for n, email in enumerate(pending, 1):
        start = time.time()
        index_email(con, email)
        log(f"[{n}/{len(pending)}] {time.time() - start:.1f}s  {email['subject'][:70]}")
    return len(pending)
