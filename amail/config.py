import os

from dotenv import load_dotenv

load_dotenv()


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


KEYRING_SERVICE = "amail"
SECRET_NAMES = ("EMAIL_PASSWORD", "TELEGRAM_TOKEN")


def _secret(name: str) -> str:
    """Secrets live in the OS credential store (Windows Credential Manager).
    A value in the environment/.env still wins, for containers that have no such store."""
    value = _get(name)
    if value:
        return value
    path = _get(name + "_FILE")          # e.g. a Docker secret mounted as a file
    if path:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    if _get("KEY_PART_FILE"):            # split-key mode: no OS credential store
        return ""
    try:
        import keyring
        return (keyring.get_password(KEYRING_SERVICE, name) or "").strip()
    except Exception:
        return ""


IMAP_HOST = _get("IMAP_HOST", "imap.gmail.com")
IS_GMAIL = "gmail" in IMAP_HOST or "googlemail" in IMAP_HOST
EMAIL_USER = _get("EMAIL_USER")
EMAIL_PASSWORD = _secret("EMAIL_PASSWORD")
if IS_GMAIL:
    EMAIL_PASSWORD = EMAIL_PASSWORD.replace(" ", "")   # app passwords are shown in groups
# Folders to read, comma separated. Empty = automatic (Gmail: All Mail; others: INBOX + Sent).
IMAP_FOLDERS = [f.strip() for f in _get("IMAP_FOLDERS").split(",") if f.strip()]
GMAIL_QUERY = _get("GMAIL_QUERY", "-category:promotions -in:draft")
EMAIL_LIMIT = int(_get("EMAIL_LIMIT", "100"))

OLLAMA_URL = _get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
LLM_MODEL = _get("LLM_MODEL", "qwen3.5:4b")
EMBED_MODEL = _get("EMBED_MODEL", "bge-m3")
# Worker threads for the models. 0 = let Ollama decide. Set it to the number of cores
# Ollama is limited to: it counts all cores of the machine, not the ones it may use.
LLM_THREADS = int(_get("LLM_THREADS", "0"))

TELEGRAM_TOKEN = _secret("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = _get("TELEGRAM_CHAT_ID")

DB_PATH = _get("DB_PATH", "data/amail.db")

# Split-key mode (for a NAS): path of the stored key half. Empty = credential-store mode.
KEY_PART_FILE = _get("KEY_PART_FILE")

# The bot fetches and indexes new mail this often. 0 turns automatic sync off.
SYNC_INTERVAL_MINUTES = float(_get("SYNC_INTERVAL_MINUTES", "60"))

# Indexing limits (characters)
DESCRIBE_BODY_CHARS = 2500   # how much of the body the LLM reads to describe it
CHUNK_CHARS = 1200           # size of one raw-text embedding chunk
MAX_CHUNKS = 5               # raw chunks per email
