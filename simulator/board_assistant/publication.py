"""Local approval UI, single-use submission reservation and fixture thread readback."""

import json

from .coordinator import reply_body, snapshot
from .intake import eligible, ingest, invalidate
from .store import LATEST_HISTORY, comment, count, digest, read_card, transaction


def review(db, key):
    row = db.execute(
        """SELECT d.* FROM requests r JOIN drafts d USING(key,generation)
                        WHERE key=? AND state='draft'""",
        (key,),
    ).fetchone()
    return dict(row) if row else None


def current(db, draft, now):
    row, card, version = snapshot(db, draft["key"])
    allowed = eligible(db, row, card)
    if version != draft["binding"] or not allowed:
        ingest(db, row, now)
        invalidate(db, draft["key"], "Approved source version is stale", "queued" if allowed else "withdrawn")
        return False
    return True


def approve(db, selected, now):
    """The private fixture UI returns the exact selection the owner saw."""
    with transaction(db):
        draft = review(db, selected["key"])
        if draft != selected or not current(db, draft, now):
            return False
        db.execute(
            "INSERT OR IGNORE INTO approvals VALUES (?,?,?,?,?,?)",
            (draft["key"], draft["generation"], draft["binding"], draft["thread"], draft["digest"], now),
        )
        return True


def reserve(db, key, now):
    with transaction(db):
        draft = db.execute(
            """SELECT d.* FROM drafts d JOIN requests r USING(key,generation)
            JOIN approvals a USING(key,generation,binding,thread,digest)
            WHERE key=? AND r.state='draft'""",
            (key,),
        ).fetchone()
        if not draft or not current(db, draft, now):
            return None
        inserted = db.execute(
            "INSERT OR IGNORE INTO publications(key,generation,reserved) VALUES (?,?,?)",
            (key, draft["generation"], now),
        ).rowcount
        if inserted:
            db.execute("UPDATE requests SET state='reserved' WHERE key=?", (key,))
            return dict(draft)
        return None


def readback(db, key, now, *, timeout=False, expired=False):
    with transaction(db):
        d = db.execute(
            """SELECT d.*,p.reason,p.permalink FROM publications p
                          JOIN drafts d USING(key,generation) WHERE key=?""",
            (key,),
        ).fetchone()
        if not d:
            return None
        count(db, "source_reads")
        matches = (
            []
            if timeout
            else db.execute(
                f"""SELECT json_extract(data,'$.origin') AS permalink FROM ({LATEST_HISTORY})
                    WHERE kind='comment' AND json_extract(data,'$.thread')=?
                    AND json_extract(data,'$.author')='board-bot' AND json_extract(data,'$.body')=?""",
                (d["thread"], d["body"]),
            ).fetchall()
        )
        if len(matches) == 1:
            link = matches[0]["permalink"]
            valid = current(db, d, now)
            db.execute(
                "UPDATE publications SET permalink=?,confirmed=coalesce(confirmed,?) WHERE key=?",
                (link, now, key),
            )
            if valid:
                db.execute("UPDATE publications SET reason=NULL WHERE key=?", (key,))
                db.execute("UPDATE requests SET state='answered',reason=NULL WHERE key=?", (key,))
            return link
        if timeout:
            reason = "Readback timeout"
        elif expired:
            reason = "Review expired"
        elif matches:
            reason = "Multiple matching replies"
        else:
            reason = d["reason"] or "No matching reply"
        db.execute(
            "UPDATE publications SET reason=?,permalink=NULL,confirmed=NULL WHERE key=?", (reason, key)
        )
        db.execute("UPDATE requests SET state='needs_recheck' WHERE key=?", (key,))
        return None


def publish(db, key, now, *, fault=None, before_post=None):
    """Only the reservation winner holds the in-memory right to call the platform once."""
    draft = reserve(db, key, now)
    if draft:
        if fault == "after_reserve":
            raise InterruptedError(fault)
        if before_post:
            before_post()
        # Independent platform operation, outside the reservation transaction. The mock
        # serializes final version verification with appending the visible thread comment.
        with transaction(db):
            generation = db.execute("SELECT generation FROM requests WHERE key=?", (key,)).fetchone()[0]
            if generation == draft["generation"] and current(db, draft, now) and fault != "expired":
                reply_id = db.execute(
                    "INSERT INTO replies(key,thread,binding,body) VALUES (?,?,?,?)",
                    (key, draft["thread"], draft["binding"], draft["body"]),
                ).lastrowid
                repo, kind, number, _ = json.loads(key)
                card = db.execute("SELECT card FROM requests WHERE key=?", (key,)).fetchone()[0]
                # Fixture-created comments use a dedicated ID range and appear in later scans.
                comment(
                    db,
                    repo,
                    json.loads(card)[1],
                    kind,
                    number,
                    10**12 + reply_id,
                    draft["body"],
                    now,
                    author="board-bot",
                    permalink=f"{draft['thread']}#reply-{reply_id}",
                )
        if fault == "after_post":
            raise InterruptedError(fault)
    return readback(db, key, now, timeout=fault == "timeout", expired=fault == "expired")


def draft_decision_reply(db, key, private_receipt, public_text, now):
    """Select outward-facing wording for a decision on this exact mention."""
    if not public_text.strip():
        raise ValueError("provide the reply text for review")
    with transaction(db):
        draft = review(db, key)
        if not draft or not current(db, draft, now):
            return None
        req = db.execute("SELECT card,revision,origin FROM requests WHERE key=?", (key,)).fetchone()
        decision = db.execute(
            "SELECT 1 FROM decisions WHERE card=? AND revision=? AND private_receipt=?",
            (req["card"], f"comment/{req['revision']}", private_receipt),
        ).fetchone()
        if not decision:
            return None
        body = reply_body(key, req["origin"], read_card(db, req["card"]), now, draft["binding"], public_text)
        generation = draft["generation"] + 1
        db.execute("UPDATE requests SET generation=? WHERE key=?", (generation, key))
        db.execute(
            "INSERT INTO drafts VALUES (?,?,?,?,?,?,?)",
            (key, generation, draft["binding"], draft["thread"], body, digest(body), now),
        )
        return review(db, key)
