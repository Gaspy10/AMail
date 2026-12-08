"""Thin Ollama client: chat with JSON output, and embeddings."""
import json

import httpx

from . import config

_client = httpx.Client(base_url=config.OLLAMA_URL, timeout=600)
_think_supported = True
_THREADS = {"num_thread": config.LLM_THREADS} if config.LLM_THREADS > 0 else {}


def chat(system: str, user: str, schema: dict | None = None) -> str:
    global _think_supported
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192, **_THREADS},
    }
    if schema:
        payload["format"] = schema
    if _think_supported:
        payload["think"] = False      # reasoning off: much faster, enough for these tasks
    r = _client.post("/api/chat", json=payload)
    if r.status_code == 400 and _think_supported and "think" in r.text.lower():
        _think_supported = False
        payload.pop("think")
        r = _client.post("/api/chat", json=payload)
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def chat_json(system: str, user: str, schema: dict) -> dict:
    return json.loads(chat(system, user, schema))


def embed(texts: list[str]) -> list[list[float]]:
    r = _client.post("/api/embed", json={"model": config.EMBED_MODEL, "input": texts,
                                         "options": dict(_THREADS)})
    r.raise_for_status()
    return r.json()["embeddings"]
