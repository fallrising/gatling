"""Authenticated fixture deliveries and resumable poll pages share one ingestion path."""

import json
import re

from .store import (
    LATEST_HISTORY,
    PERIOD,
    PREFIX,
    count,
    digest,
    encode,
    latest,
    read_card,
    transaction,
)


def binding(revision, card):
    # Evidence and clause edits also invalidate the answer, even at an unchanged head.
    if not card:
        return encode({"question_revision": revision, "card": None})
    return encode(
        {
            "question_revision": revision,
            "spec_revision": card["spec_revision"],
            "candidates": [(p["number"], p["head"]) for p in card["candidates"]],
            "receipt_scope": "spec-clause-head",
            "evidence_digest": digest(encode([card["clauses"], card["candidates"]])),
        }
    )


def owner_item(db, card, revision, question, options, impact, origin, now):
    db.execute(
        "INSERT OR IGNORE INTO inbox VALUES (?,?,?,?,?,?,?)",
        (card, revision, question, encode(options), impact, origin, now),
    )


def eligible(db, row, card):
    repo, kind, number, cid = json.loads(row["entity"])
    cfg_repo, issue = json.loads(row["card"])
    data = json.loads(row["data"])
    allowed_thread = (
        kind == "issue"
        and number == issue
        or kind == "pr"
        and card
        and any(p["number"] == number for p in card["candidates"])
    )
    return (
        repo == cfg_repo
        and allowed_thread
        and type(cid) is int
        and cid > 0
        and data["author"] in ("developer", "owner")
        and not data["body"].startswith(PREFIX)
        and re.match(r"^/ask-grok\s+\S", data["body"])
        and not db.execute("SELECT 1 FROM publications WHERE permalink=?", (data["origin"],)).fetchone()
    )


def invalidate(db, key, reason, next_state):
    pub = db.execute("SELECT permalink FROM publications WHERE key=?", (key,)).fetchone()
    if pub:
        db.execute("UPDATE publications SET reason=? WHERE key=?", (reason, key))
        next_state = "needs_recheck"
    db.execute(
        "UPDATE requests SET state=?,reason=?,generation=generation+1,lease=NULL WHERE key=?",
        (next_state, reason, key),
    )


def ingest(db, event, now):
    """Caller owns page/delivery transaction. Always consult the latest source revision."""
    key, card_id = event["entity"], event["card"]
    if not db.execute(
        "SELECT 1 FROM configured WHERE card=? AND source=?", (card_id, event["source"])
    ).fetchone():
        return
    if event["kind"] == "card":
        row = latest(db, "card", card_id)
        card = json.loads(row["data"])
        db.execute(
            """INSERT INTO projection VALUES (?,?,?,?) ON CONFLICT(card) DO UPDATE SET
            version=excluded.version,observed=max(observed,excluded.observed),data=excluded.data""",
            (card_id, row["id"], now, row["data"]),
        )
        q = card["owner_question"]
        # The source owns card-level questions. Mention-derived questions are separate.
        active_revision = "source/" + q["revision"] if q else ""
        db.execute(
            "DELETE FROM inbox WHERE card=? AND revision LIKE 'source/%' AND revision<>?",
            (card_id, active_revision),
        )
        if q:
            owner_item(
                db, card_id, active_revision, q["question"], q["options"], q["impact"], card["origin"], now
            )
        for draft in db.execute(
            """SELECT r.key,r.revision,d.binding FROM requests r JOIN drafts d
                USING(key,generation) WHERE r.card=? AND r.state IN ('draft','reserved','answered')""",
            (card_id,),
        ).fetchall():
            if draft["binding"] != binding(draft["revision"], card):
                invalidate(db, draft["key"], "Source version changed", "queued")
    elif event["kind"] == "comment":
        row = latest(db, "comment", key)
        card = read_card(db, row["card"])
        req = db.execute("SELECT * FROM requests WHERE key=?", (key,)).fetchone()
        allowed = eligible(db, row, card)
        if req and req["revision"] != row["id"]:
            db.execute(
                "DELETE FROM inbox WHERE card=? AND revision=?", (req["card"], f"comment/{req['revision']}")
            )
            invalidate(db, key, "Question edited", "queued" if allowed else "withdrawn")
            db.execute(
                "UPDATE requests SET revision=?,question_digest=? WHERE key=?",
                (row["id"], digest(json.loads(row["data"])["body"]), key),
            )
        elif allowed and not req:
            db.execute(
                "INSERT INTO requests(key,card,revision,origin,question_digest,state) VALUES (?,?,?,?,?,'queued')",
                (
                    key,
                    row["card"],
                    row["id"],
                    json.loads(row["data"])["origin"],
                    digest(json.loads(row["data"])["body"]),
                ),
            )


def deliver(db, event_id, now, *, verified):
    if not verified:
        return
    with transaction(db):
        event = db.execute("SELECT * FROM history WHERE id=?", (event_id,)).fetchone()
        if event:
            ingest(db, event, now)


def page(db, source, now, size=32, *, interrupt=False):
    """Commit a page and its checkpoint together. Multiple scanners may finish one window."""
    if size < 1:
        raise ValueError("page size must be positive")
    with transaction(db):
        db.execute("INSERT OR IGNORE INTO scan_cursor(source) VALUES (?)", (source,))
        c = db.execute("SELECT * FROM scan_cursor WHERE source=?", (source,)).fetchone()
        upper = c["upper"]
        if upper is None:
            if now <= c["last_upper"]:
                return False
            upper, stamp, stable = now, c["last_upper"] - PERIOD, 0
        else:
            stamp, stable = c["at"], c["stable_id"]
        count(db, "source_reads")
        rows = db.execute(
            """SELECT * FROM history WHERE source=? AND (at,id)>(?,?) AND at<=?
                             ORDER BY at,id LIMIT ?""",
            (source, stamp, stable, upper, size),
        ).fetchall()
        for row in rows:
            ingest(db, row, now)
        if interrupt:
            raise InterruptedError("before cursor commit")
        if len(rows) == size:
            db.execute(
                "UPDATE scan_cursor SET upper=?,at=?,stable_id=? WHERE source=?",
                (upper, rows[-1]["at"], rows[-1]["id"], source),
            )
            return True
        db.execute(
            "UPDATE scan_cursor SET last_upper=?,upper=NULL,at=NULL,stable_id=NULL WHERE source=?",
            (upper, source),
        )
        return now > upper


def scan(db, now, *, full=False, size=32):
    sources = db.execute("SELECT DISTINCT source FROM configured").fetchall()
    for (source,) in sources:
        while page(db, source, now, size):
            pass
    if full:
        with transaction(db):
            # Also finds late-visible comments whose timestamps predate the overlap.
            count(db, "source_reads")
            rows = db.execute(f"""SELECT h.* FROM ({LATEST_HISTORY}) h
                JOIN configured c USING(card) ORDER BY h.id""").fetchall()
            for row in rows:
                ingest(db, row, now)
