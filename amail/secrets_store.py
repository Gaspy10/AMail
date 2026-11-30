"""Move secrets into the OS credential store: python -m amail login"""
import getpass
import os
import re

import keyring
from dotenv import dotenv_values

from . import config

ENV_FILE = ".env"
LABELS = {
    "EMAIL_PASSWORD": "Mailbox password",
    "TELEGRAM_TOKEN": "Telegram bot token",
}


def _blank_in_env(name: str) -> None:
    with open(ENV_FILE, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(rf"(?m)^(\s*{name}\s*=).*$", r"\1", text)
    with open(ENV_FILE, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _login_split() -> None:
    """Split-key mode: the mailbox password goes inside the encrypted database."""
    from . import db
    con = db.connect()                  # asks for the owner's key half
    value = getpass.getpass("Mailbox password (Enter to keep current): ").strip()
    if value:
        db.set_secret(con, "EMAIL_PASSWORD", value)
        print("Mailbox password: saved inside the encrypted database")
    con.close()
    print("Telegram bot token: not stored here. The locked bot needs it to reach you, "
          "so provide it as TELEGRAM_TOKEN or TELEGRAM_TOKEN_FILE.")


def login(from_env_only: bool = False) -> None:
    if config.KEY_PART_FILE:
        _login_split()
        return
    in_file = dotenv_values(ENV_FILE) if os.path.exists(ENV_FILE) else {}
    for name in config.SECRET_NAMES:
        label = LABELS[name]
        value = (in_file.get(name) or "").strip()
        if value:
            keyring.set_password(config.KEYRING_SERVICE, name, value)
            _blank_in_env(name)
            print(f"{label}: moved from .env to the credential store")
            continue
        if from_env_only:
            stored = keyring.get_password(config.KEYRING_SERVICE, name)
            print(f"{label}: {'already in the credential store' if stored else 'not set'}")
            continue
        value = getpass.getpass(f"{label} (Enter to keep current): ").strip()
        if value:
            keyring.set_password(config.KEYRING_SERVICE, name, value)
            print(f"{label}: saved to the credential store")


def logout() -> None:
    for name in config.SECRET_NAMES:
        try:
            keyring.delete_password(config.KEYRING_SERVICE, name)
            print(f"{LABELS[name]}: removed from the credential store")
        except keyring.errors.PasswordDeleteError:
            pass
