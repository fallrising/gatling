"""Submit a coordination reply for review once per trigger and probe."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess

from grok_ack import REPO


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS submissions "
                   "(origin TEXT, probe TEXT, card TEXT, PRIMARY KEY(origin, probe))")


def submit(database, pr, trigger, probe, adapter):
    if min(pr, trigger) < 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", probe):
        raise ValueError("invalid request identity")
    origin = f"https://github.com/{REPO}/pull/{pr}#issuecomment-{trigger}"
    key = (origin, probe)
    request = {"origin": origin, "probe": probe}
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=rw",
                                 uri=True, timeout=15)) as db:
        with db:
            won = db.execute("INSERT INTO submissions VALUES (?, ?, NULL) "
                             "ON CONFLICT(origin, probe) DO NOTHING", key).rowcount == 1
            card, = db.execute("SELECT card FROM submissions WHERE origin=? AND probe=?", key).fetchone()
        if card is not None:
            return {"status": "submitted", "card": card}

        # Even the first call checks for a card already visible at the provider.
        cards = adapter("lookup", request)
        if cards == [] and won:
            adapter("submit", request)
            cards = adapter("lookup", request)
        if not isinstance(cards, list) or any(not isinstance(c, str) or not c.strip() for c in cards):
            raise ValueError("lookup must return an array of nonempty card IDs")
        if len(cards) != 1:
            return {"status": "conflict" if cards else "awaiting_readback"}
        with db:
            db.execute("UPDATE submissions SET card=? WHERE origin=? AND probe=? AND card IS NULL",
                       (cards[0], *key))
            card, = db.execute("SELECT card FROM submissions WHERE origin=? AND probe=?", key).fetchone()
        if card != cards[0]:
            return {"status": "conflict"}
        return {"status": "submitted", "card": card}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init")
    send = commands.add_parser("submit")
    send.add_argument("--adapter", required=True, type=Path)
    send.add_argument("pr", type=int)
    send.add_argument("trigger", type=int)
    send.add_argument("probe")
    args = parser.parse_args()
    if args.action == "init":
        initialize(args.database)
        return 0

    def call(action, request):
        result = subprocess.run([str(args.adapter.resolve()), action], input=json.dumps(request),
                                text=True, capture_output=True, check=True, timeout=30)
        if action == "lookup":
            return json.loads(result.stdout)

    try:
        result = submit(args.database, args.pr, args.trigger, args.probe, call)
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "error", "error": type(exc).__name__}))
        return 1
    print(json.dumps(result))
    return 0 if result["status"] == "submitted" else 2


if __name__ == "__main__":
    raise SystemExit(main())
