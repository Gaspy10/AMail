"""Telegram interface: any text message is a search; /sync fetches and indexes new mail."""
import asyncio
import re

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from . import config, db, index, mail, search

_lock = asyncio.Lock()      # one LLM job at a time


def _allowed(update: Update) -> bool:
    return bool(config.TELEGRAM_CHAT_ID) and str(update.effective_chat.id) == config.TELEGRAM_CHAT_ID


async def _guard(update: Update) -> bool:
    if _allowed(update):
        return True
    if not config.TELEGRAM_CHAT_ID:
        await update.message.reply_text(
            f"Your chat id is {update.effective_chat.id}. "
            "Put it in .env as TELEGRAM_CHAT_ID and restart the bot."
        )
    return False


def _defang(text: str) -> str:
    """Sender, subject and description come from untrusted email: keep Telegram from
    turning anything in them into a tappable link."""
    text = re.sub(r"(?i)\bhttp(s?)://", r"hxxp\1://", text)
    return re.sub(r"(?<=\w)\.(?=[A-Za-z]{2,})", "[.]", text)


def _do_search(question: str) -> list[str]:
    con = db.connect()
    try:
        results = []
        for email in search.search(con, question):
            text = search.format_result(email)
            # The Gmail link on the last line is built by us, not by the email.
            body, sep, link = text.rpartition("\nhttps://mail.google.com/")
            results.append(_defang(body) + sep + link if sep else _defang(text))
        return results
    finally:
        con.close()


def _do_sync() -> str:
    con = db.connect()
    try:
        added = mail.sync(con, log=lambda *_: None)
        indexed = index.index_pending(con, log=lambda *_: None)
        return f"Downloaded {added} new emails, indexed {indexed}."
    finally:
        con.close()


def _do_status() -> str:
    con = db.connect()
    try:
        total, indexed = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(indexed), 0) FROM emails"
        ).fetchone()
        return f"{total} emails stored, {indexed} indexed."
    finally:
        con.close()


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update):
        return
    await update.message.reply_text("Searching…")
    async with _lock:
        try:
            results = await asyncio.to_thread(_do_search, update.message.text)
        except Exception as exc:
            await update.message.reply_text(f"Search failed: {exc}")
            return
    if not results:
        await update.message.reply_text("No matching email found.")
    for text in results[:5]:
        await update.message.reply_text(text, disable_web_page_preview=True)


async def on_sync(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update):
        return
    await update.message.reply_text("Syncing and indexing, this can take a few minutes…")
    async with _lock:
        try:
            await update.message.reply_text(await asyncio.to_thread(_do_sync))
        except Exception as exc:
            await update.message.reply_text(f"Sync failed: {exc}")


async def on_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await _guard(update):
        await update.message.reply_text(await asyncio.to_thread(_do_status))


def run() -> None:
    if not config.TELEGRAM_TOKEN:
        raise RuntimeError("Set TELEGRAM_TOKEN in .env")
    app = Application.builder().token(config.TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("sync", on_sync))
    app.add_handler(CommandHandler("status", on_status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("Bot running. Press Ctrl+C to stop.")
    app.run_polling()
