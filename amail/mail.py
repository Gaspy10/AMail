"""Read-only mailbox sync over IMAP: the newest N emails (Gmail or any IMAP provider)."""
import re
import sqlite3
from datetime import timezone

from bs4 import BeautifulSoup
from imap_tools import AND, MailBox

from . import config, db

# Lines that start the quoted history of a reply (English and Czech clients).
_QUOTE_START = re.compile(
    r"^(On .{5,200} wrote:|Dne .{5,200} napsal(\(a\)|a)?:?|.{0,80}napsal(\(a\)|a)? dne .*|"
    r"-{2,}\s*(Original Message|Původní zpráva|Původní e-?mail).*|"
    r"From: .+|Od: .+|_{10,})\s*$",
    re.IGNORECASE,
)
_FORWARD_SUBJECT = re.compile(r"^\s*(fwd?|přeposl\w*)\s*:", re.IGNORECASE)
_FORWARD_MARKER = re.compile(
    r"^-{2,}\s*(Forwarded message|Přeposlaná zpráva|Původní e-?mail|Původní zpráva).*$",
    re.IGNORECASE,
)


def clean_body(text: str, html: str, subject: str = "") -> str:
    # In a forward the "quoted" part is the actual content, so nothing is cut.
    forward = bool(_FORWARD_SUBJECT.match(subject)) or "Forwarded message" in text[:2000]
    if not text.strip() and html:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "head"] + ([] if forward else ["blockquote"])):
            tag.decompose()
        text = soup.get_text("\n")
    lines = []
    for line in text.replace("\r", "").split("\n"):
        stripped = line.strip()
        if forward:
            if not _FORWARD_MARKER.match(stripped):
                lines.append(stripped.lstrip("> "))
            continue
        if _QUOTE_START.match(stripped) and lines:
            break                       # everything below is quoted history
        if stripped.startswith(">"):
            continue
        if stripped == "--":
            break                       # signature delimiter
        lines.append(stripped)
    text = "\n".join(lines)
    # Links (mostly tracking URLs in newsletters) cost the LLM time and carry no meaning.
    text = re.sub(r"<?https?://\S+>?", "", text)
    text = re.sub(r"\[image:[^\]]*\]", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _folders(mailbox: MailBox) -> list[str]:
    if config.IMAP_FOLDERS:
        return config.IMAP_FOLDERS
    listed = mailbox.folder.list()
    if config.IS_GMAIL:                 # All Mail holds everything, including sent mail
        return [f.name for f in listed if "\\All" in f.flags][:1] or ["INBOX"]
    return ["INBOX"] + [f.name for f in listed if "\\Sent" in f.flags]


def _search(mailbox: MailBox) -> list[str]:
    if config.IS_GMAIL:
        query = config.GMAIL_QUERY.replace("\\", "").replace('"', "")
        return mailbox.uids(f'X-GM-RAW "{query}"', charset="UTF-8")
    return mailbox.uids("ALL")


def sync(con: sqlite3.Connection, log=print) -> int:
    """Download emails that are not in the database yet. Returns how many were added."""
    # In split-key mode the mailbox password lives inside the encrypted database.
    password = config.EMAIL_PASSWORD or db.get_secret(con, "EMAIL_PASSWORD")
    if not config.EMAIL_USER or not password:
        raise RuntimeError("Set EMAIL_USER in .env and the password with: python -m amail login")

    rows = []
    with MailBox(config.IMAP_HOST).login(
        config.EMAIL_USER, password, initial_folder=None
    ) as mailbox:
        for folder in _folders(mailbox):
            mailbox.folder.set(folder, readonly=True)
            uids = sorted(_search(mailbox), key=int)[-config.EMAIL_LIMIT:]
            log(f"{folder}: reading the {len(uids)} newest emails")
            if not uids:
                continue
            for msg in mailbox.fetch(AND(uid=uids), mark_seen=False, bulk=50):
                headers = msg.headers
                message_id = (headers.get("message-id") or [""])[0].strip() or f"{folder}-{msg.uid}"
                if con.execute("SELECT 1 FROM emails WHERE message_id = ?", (message_id,)).fetchone():
                    continue
                date = msg.date.astimezone(timezone.utc) if msg.date.tzinfo else msg.date
                rows.append((
                    message_id,
                    (headers.get("in-reply-to") or [""])[0].strip() or None,
                    msg.from_values.name if msg.from_values else "",
                    msg.from_ or "",
                    ", ".join(msg.to),
                    date.replace(tzinfo=None).isoformat(),
                    msg.subject or "",
                    clean_body(msg.text or "", msg.html or "", msg.subject or ""),
                    ", ".join(a.filename for a in msg.attachments if a.filename),
                ))

    # Newest EMAIL_LIMIT across all folders, stored oldest first so a reply
    # is indexed after the message it answers.
    rows = sorted(rows, key=lambda r: r[5])[-config.EMAIL_LIMIT:]
    added = 0
    for row in rows:
        added += con.execute(
            """INSERT OR IGNORE INTO emails (message_id, in_reply_to, from_name, from_addr,
                                             to_addrs, date, subject, body, attachments)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            row,
        ).rowcount
    con.commit()
    log(f"Added {added} new emails")
    return added
