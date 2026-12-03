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
            "source_observed": max(row["at"], card["source_time"]) if card else row["at"],
        }


# The offline model recognizes evidence questions positively. An unfamiliar AC-bearing
# instruction needs owner clarification before it can become a claim about a passing test.
EVIDENCE_QUESTION = re.compile(
    r"(?:(?:please\s+)?(?:verify|check|review|show)(?:\s+(?:the\s+)?evidence\s+for)?\s+"
    r"|(?:請)?(?:核對|查驗|檢查|確認)\s*|(?:did|does)\s+)?"
    r"(?:H\d+\s*(?:的\s*)?)?AC\s*\d+"
    r"(?:\s*(?:的)?(?:證據|專測|是否通過|通過了嗎|過了嗎)|\s+(?:pass|evidence))?[?？。.!]?",
    re.IGNORECASE,
)
OWNER_ACTION = re.compile(
    r"同意|批准|取消|放寬|合併|改規格|派工|修改|變更|更改|修訂|撤銷|調整|移除|"
    r"\b(approve[ds]?|cancel|merge|relax|dispatch|waive|drop|remove|change|revise)\b",
    re.IGNORECASE,
)


def compose(job):
    data = job["comment"]
    question = data["body"].removeprefix("/ask-grok").strip()
    match = re.search(r"AC\s*(\d+)", question, re.IGNORECASE)
    product = bool(OWNER_ACTION.search(question))
    if product:
        answer = "KC must decide the requested change. The existing acceptance criteria still apply."
    elif match and EVIDENCE_QUESTION.fullmatch(question):
        _, answer = evidence(job["card"], "AC" + match[1])
    elif match:
        product = True
        answer = "KC clarification needed: verify existing evidence or revise the requirement?"
    else:
        answer = "Please specify the SDD acceptance criterion to verify."
    return product, reply_body(
        job["key"], data["origin"], job["card"], job["source_observed"], job["binding"], answer
    )


def reply_body(key, origin, card, observed, binding, answer):
    version = "Card version unknown."
    if card:
        candidates = ", ".join(f"PR {p['number']} {p['head']} {p['url']}" for p in card["candidates"])
        version = f"SDD {card['spec_revision']}; candidates: {candidates or '(none)'}"
    return "\n".join(
        [
            PREFIX,
            f"Request {key}",
            f"Original {origin}",
            f"Source: offline issue/PR and SDD evidence, source observation t={observed}.",
            version,
            f"Reviewed version {digest(binding)}",
            answer,
        ]
    )


def finish(db, job, now):
    product, body = compose(job)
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
