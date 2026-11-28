"""Read-only Gmail sync over IMAP: newest N emails matching a Gmail search."""
import re
import sqlite3
from datetime import timezone

from bs4 import BeautifulSoup
from imap_tools import AND, MailBox

from . import config

# Lines that start the quoted history of a reply (English and Czech clients).
_QUOTE_START = re.compile(
    r"^(On .{5,200} wrote:|Dne .{5,200} napsal(\(a\)|a)?:?|.{0,80}napsal(\(a\)|a)? dne .*|"
    r"-{2,}\s*(Original Message|Původní zpráva|Forwarded message).*|"
    r"From: .+|Od: .+|_{10,})\s*$",
    re.IGNORECASE,
)


def clean_body(text: str, html: str) -> str:
    if not text.strip() and html:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "head", "blockquote"]):
            tag.decompose()
        text = soup.get_text("\n")
    lines = []
    for line in text.replace("\r", "").split("\n"):
        stripped = line.strip()
        if _QUOTE_START.match(stripped) and lines:
            break                       # everything below is quoted history
        if stripped.startswith(">"):
            continue
        if stripped == "--":
            break                       # signature delimiter
        lines.append(stripped)
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _all_mail_folder(mailbox: MailBox) -> str:
    for folder in mailbox.folder.list():
        if "\\All" in folder.flags:
            return folder.name
    return "INBOX"


def sync(con: sqlite3.Connection, log=print) -> int:
    """Download emails that are not in the database yet. Returns how many were added."""
    if not config.GMAIL_USER or not config.GMAIL_APP_PASSWORD:
        raise RuntimeError("Set GMAIL_USER and GMAIL_APP_PASSWORD in .env")

    added = 0
    with MailBox("imap.gmail.com").login(
        config.GMAIL_USER, config.GMAIL_APP_PASSWORD, initial_folder=None
    ) as mailbox:
        folder = _all_mail_folder(mailbox)
        mailbox.folder.set(folder, readonly=True)

        query = config.GMAIL_QUERY.replace("\\", "").replace('"', "")
        uids = mailbox.uids(f'X-GM-RAW "{query}"', charset="UTF-8")
        uids = sorted(uids, key=int)[-config.EMAIL_LIMIT:]
        log(f"{folder}: {len(uids)} newest emails match '{query}'")
        if not uids:
            return 0

        # Oldest first, so a reply can find the message it answers.
        for msg in mailbox.fetch(AND(uid=uids), mark_seen=False, bulk=50):
            headers = msg.headers
            message_id = (headers.get("message-id") or [""])[0].strip() or f"uid-{msg.uid}"
            if con.execute("SELECT 1 FROM emails WHERE message_id = ?", (message_id,)).fetchone():
                continue
            date = msg.date.astimezone(timezone.utc).isoformat() if msg.date.tzinfo else msg.date.isoformat()
            con.execute(
                """INSERT INTO emails (message_id, in_reply_to, from_name, from_addr, to_addrs,
                                       date, subject, body, attachments)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    message_id,
                    (headers.get("in-reply-to") or [""])[0].strip() or None,
                    msg.from_values.name if msg.from_values else "",
                    msg.from_ or "",
                    ", ".join(msg.to),
                    date,
                    msg.subject or "",
                    clean_body(msg.text or "", msg.html or ""),
                    ", ".join(a.filename for a in msg.attachments if a.filename),
                ),
            )
            added += 1
        con.commit()
    log(f"Added {added} new emails")
    return added
