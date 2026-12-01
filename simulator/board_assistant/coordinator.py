"""Deterministic evidence reader and private owner workflow."""

import json
import re

from .intake import binding, eligible, ingest, invalidate, owner_item
from .store import PREFIX, count, digest, evidence, latest, read_card, transaction


def snapshot(db, key):
    row = latest(db, "comment", key)
    card = read_card(db, row["card"])
    return row, card, binding(row["id"], card)


def claim(db, now, lease=15):
    with transaction(db):
        req = db.execute(
            """SELECT * FROM requests WHERE state='queued' OR (state='working' AND lease<=?)
                            ORDER BY revision LIMIT 1""",
            (now,),
        ).fetchone()
        if not req:
            return None
        row, card, version = snapshot(db, req["key"])
        if row["id"] != req["revision"] or not eligible(db, row, card):
            ingest(db, row, now)
            if not eligible(db, row, card):
                invalidate(db, req["key"], "Mention withdrawn", "withdrawn")
                return None
        generation = db.execute(
            """UPDATE requests SET state='working',lease=?,generation=generation+1
            WHERE key=? RETURNING generation""",
            (now + lease, req["key"]),
        ).fetchone()[0]
        count(db, "model_calls")
        return {
            "key": req["key"],
            "card_id": req["card"],
            "generation": generation,
            "binding": version,
            "comment": json.loads(row["data"]),
            "card": card,
            "revision": row["id"],
        }


def compose(job, now):
    data = job["comment"]
    question = data["body"]
    product = bool(
        re.search(
            r"放寬|合併|改規格|派工|KC 同意|\b(merge|relax|dispatch|change spec)\b", question, re.IGNORECASE
        )
    )
    match = re.search(r"AC\s*(\d+)", question, re.IGNORECASE)
    if product:
        answer = "KC must decide the requested change. The existing acceptance criteria still apply."
    elif match:
        _, answer = evidence(job["card"], "AC" + match[1])
    else:
        answer = "Please specify the SDD acceptance criterion to verify."
    return product, reply_body(job["key"], data["origin"], job["card"], now, answer)


def reply_body(key, origin, card, now, answer):
    version = "Card version unknown."
    if card:
        candidates = ", ".join(f"PR {p['number']} {p['head']} {p['url']}" for p in card["candidates"])
        version = f"SDD {card['spec_revision']}; candidates: {candidates or '(none)'}"
    return "\n".join(
        [
            PREFIX,
            f"Request {key}",
            f"Original {origin}",
            f"Source: offline issue/PR and SDD evidence, observed t={now}.",
            version,
            answer,
        ]
    )


def finish(db, job, now):
    product, body = compose(job, now)
    key, gen = job["key"], job["generation"]
    with transaction(db):
        req = db.execute("SELECT generation,state FROM requests WHERE key=?", (key,)).fetchone()
        if req["generation"] != gen or req["state"] != "working":
            return False
        row, card, version = snapshot(db, key)
        if version != job["binding"] or not eligible(db, row, card):
            ingest(db, row, now)
            invalidate(
                db,
                key,
                "Source changed during evidence collection",
                "queued" if eligible(db, row, card) else "withdrawn",
            )
            return False
        if product:
            owner_item(
                db,
                job["card_id"],
                f"comment/{job['revision']}",
                job["comment"]["body"],
                ["Keep the current requirement", "Request a revision"],
                "Changing the requirement would require updated acceptance evidence.",
                job["comment"]["origin"],
                now,
            )
        db.execute(
            "INSERT INTO drafts VALUES (?,?,?,?,?,?,?)",
            (key, gen, version, job["comment"]["thread"], body, digest(body), now),
        )
        db.execute("UPDATE requests SET state='draft',reason=NULL,lease=NULL WHERE key=?", (key,))
        return True


def work(db, now):
    job = claim(db, now)
    return bool(job and finish(db, job, now))


def decide(db, card, revision, scope, answer, private_receipt):
    with transaction(db):
        if (
            not all((scope, answer, private_receipt))
            or not db.execute("SELECT 1 FROM inbox WHERE card=? AND revision=?", (card, revision)).fetchone()
        ):
            raise ValueError("a decision requires an identified private question, scope and receipt")
        db.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?)", (card, revision, scope, answer, private_receipt)
        )
