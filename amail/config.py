import os

from dotenv import load_dotenv

load_dotenv()


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


GMAIL_USER = _get("GMAIL_USER")
GMAIL_APP_PASSWORD = _get("GMAIL_APP_PASSWORD").replace(" ", "")
GMAIL_QUERY = _get("GMAIL_QUERY", "-category:promotions -in:draft")
EMAIL_LIMIT = int(_get("EMAIL_LIMIT", "100"))

OLLAMA_URL = _get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
LLM_MODEL = _get("LLM_MODEL", "qwen3.5:4b")
EMBED_MODEL = _get("EMBED_MODEL", "bge-m3")

TELEGRAM_TOKEN = _get("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = _get("TELEGRAM_CHAT_ID")

DB_PATH = _get("DB_PATH", "data/amail.db")

# Indexing limits (characters)
DESCRIBE_BODY_CHARS = 2500   # how much of the body the LLM reads to describe it
CHUNK_CHARS = 1200           # size of one raw-text embedding chunk
MAX_CHUNKS = 5               # raw chunks per email
