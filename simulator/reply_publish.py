"""Offline adapter for an already-approved coordination reply, with an injected comment store."""
from contextlib import closing
import hashlib
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))
from grok_ack import FIELDS, REPO, inspect, reply_fields


def publish_approved(database, pr, trigger, probe, body, read_thread, post_once):
    """Both callbacks operate on the specified PR. post_once must never retry a write."""
    if (type(pr) is not int or type(trigger) is not int or min(pr, trigger) < 1
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", probe)):
        raise ValueError("invalid PR, trigger or probe")
    origin = f"https://github.com/{REPO}/pull/{pr}#issuecomment-{trigger}"
    lines = body.splitlines()
    fields = reply_fields(lines)
    if (lines[:1] != ["Grok Bot 協調回覆"] or fields.get("識別碼") != [probe]
            or fields.get("觸發留言") != [origin] or any(len(fields.get(k, [])) != 1 for k in FIELDS)):
        raise ValueError("approved text does not match the coordination request")

    digest = hashlib.sha256(body.encode()).hexdigest()
    # The permalink includes the repository and PR. A push or a second click has the same key.
    key = (origin, probe)
    with closing(sqlite3.connect(database, timeout=10)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS replies (origin TEXT, probe TEXT, digest TEXT NOT NULL,"
                       " url TEXT, PRIMARY KEY(origin, probe))")
            claimed = db.execute("INSERT INTO replies VALUES (?, ?, ?, NULL) "
                                 "ON CONFLICT(origin, probe) DO NOTHING", (*key, digest)).rowcount == 1
            approved_digest, url = db.execute("SELECT digest, url FROM replies WHERE origin=? AND probe=?", key).fetchone()
        if url:
            return {"status": "posted", "url": url}

        def readback():
            comments = read_thread(pr)
            observation = inspect(comments, pr, trigger, probe)
            if observation["incomplete"] or len(observation["replies"]) > 1:
                return {"status": "conflict"}
            if observation["replies"]:
                link = observation["replies"][0]["url"]
                seen = next(c["body"] for c in comments if c["html_url"] == link)
                if hashlib.sha256(seen.encode()).hexdigest() != approved_digest:
                    return {"status": "conflict"}
                with db:
                    db.execute("UPDATE replies SET url=? WHERE origin=? AND probe=?", (link, *key))
                return {"status": "posted", "url": link}
            return {"status": "awaiting_readback"}

        result = readback()
        if claimed and result["status"] == "awaiting_readback":
            post_once(pr, body)
            result = readback()
        return result
