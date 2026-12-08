"""Command line: python -m amail <sync|search|status|bot>"""
import argparse
import sys
import time

from . import db, index, mail, search


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="amail")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sync", help="download new emails from the mailbox and index them")
    sub.add_parser("index", help="index emails already downloaded")
    sub.add_parser("seed", help="load invented test emails (no Gmail needed) and index them")
    p_search = sub.add_parser("search", help="search emails with a natural-language question")
    p_search.add_argument("question", nargs="+")
    p_search.add_argument("-v", "--verbose", action="store_true")
    sub.add_parser("list", help="show every stored email with its LLM description")
    sub.add_parser("status", help="show how many emails are stored and indexed")
    sub.add_parser("bot", help="run the Telegram bot")
    p_login = sub.add_parser("login", help="store the mailbox password and Telegram token "
                                           "in the OS credential store instead of .env")
    p_login.add_argument("--from-env", action="store_true",
                         help="only move values found in .env, do not prompt")
    sub.add_parser("logout", help="remove stored secrets from the OS credential store")
    sub.add_parser("split-init", help="set up split-key mode: create the stored key half "
                                      "(KEY_PART_FILE) and show your half once")
    args = parser.parse_args()

    if args.command == "split-init":
        from . import config
        if not config.KEY_PART_FILE:
            sys.exit("Set KEY_PART_FILE in .env first, e.g. KEY_PART_FILE=data/key.part")
        owner_half = db.split_init()
        print(f"Stored half written to {config.KEY_PART_FILE}\n\n"
              f"Your half (shown only now, keep it somewhere safe off this machine):\n\n"
              f"    {owner_half}\n\n"
              "Neither half opens the database alone. If you lose yours, the database\n"
              "cannot be opened and has to be rebuilt from the mailbox.\n")
        if sys.stdin and sys.stdin.isatty():
            # Finish the setup in one go: create the database and store the mailbox password.
            import getpass
            db.unlock(owner_half)
            password = getpass.getpass("Mailbox password (stored inside the encrypted database, "
                                       "Enter to skip): ").strip()
            if password:
                con = db.connect()
                db.set_secret(con, "EMAIL_PASSWORD", password)
                con.close()
                print("Mailbox password saved. Start the bot and send it /unlock <your words>.")
            else:
                print("No password stored. Add it later with: python -m amail login")
        return

    if args.command in ("login", "logout"):
        from . import secrets_store
        secrets_store.login(args.from_env) if args.command == "login" else secrets_store.logout()
        return

    if args.command == "bot":
        from . import bot
        bot.run()
        return

    con = db.connect()
    if args.command == "sync":
        mail.sync(con)
        index.index_pending(con)
    elif args.command == "seed":
        from . import mock
        print(f"Added {mock.seed(con)} mock emails")
        index.index_pending(con)
    elif args.command == "index":
        index.index_pending(con)
    elif args.command == "list":
        for e in con.execute("SELECT * FROM emails ORDER BY date"):
            print(f"{e['date'][:10]}  {e['from_name'] or e['from_addr']}  |  {e['subject']}")
            print(f"  {e['description'] or '(not indexed yet)'}\n")
    elif args.command == "status":
        total, indexed = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(indexed), 0) FROM emails"
        ).fetchone()
        print(f"{total} emails stored, {indexed} indexed")
    elif args.command == "search":
        start = time.time()
        results = search.search(
            con, " ".join(args.question), log=print if args.verbose else lambda *_: None
        )
        if not results:
            print("No matching email found.")
        for email in results:
            print(search.format_result(email), end="\n\n")
        print(f"({time.time() - start:.1f}s)")


if __name__ == "__main__":
    main()
