"""One-host fixture source, durable coordinator state and read-only board views."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager

PREFIX = "Grok Bot 協調回覆"
PERIOD = 60


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def connect(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=15)
    db.row_factory = sqlite3.Row
    return db


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()


def initialize(db):
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE configured(card TEXT PRIMARY KEY, source INTEGER NOT NULL);
        CREATE TABLE history(id INTEGER PRIMARY KEY, source INTEGER NOT NULL, at INTEGER NOT NULL,
            kind TEXT NOT NULL, card TEXT NOT NULL, entity TEXT NOT NULL, data TEXT NOT NULL);
        CREATE INDEX pages ON history(source, at, id);
        CREATE INDEX versions ON history(kind, entity, at, id);
        CREATE TABLE projection(card TEXT PRIMARY KEY, version INTEGER, observed INTEGER, data TEXT);
        CREATE TABLE scan_cursor(source INTEGER PRIMARY KEY, last_upper INTEGER NOT NULL DEFAULT -1,
            upper INTEGER, at INTEGER, stable_id INTEGER);
        CREATE TABLE requests(key TEXT PRIMARY KEY, card TEXT NOT NULL, revision INTEGER NOT NULL,
            origin TEXT NOT NULL, question_digest TEXT NOT NULL, state TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
            lease INTEGER, reason TEXT);
        CREATE TABLE drafts(key TEXT NOT NULL, generation INTEGER NOT NULL, binding TEXT NOT NULL,
            thread TEXT NOT NULL, body TEXT NOT NULL, digest TEXT NOT NULL, created INTEGER NOT NULL,
            PRIMARY KEY(key,generation));
        CREATE TABLE approvals(key TEXT NOT NULL, generation INTEGER NOT NULL, binding TEXT NOT NULL,
            thread TEXT NOT NULL, digest TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(key,generation));
        CREATE TABLE publications(key TEXT PRIMARY KEY, generation INTEGER NOT NULL, reserved INTEGER NOT NULL,
            reason TEXT, permalink TEXT, confirmed INTEGER);
        CREATE TABLE replies(id INTEGER PRIMARY KEY, key TEXT, thread TEXT, binding TEXT, body TEXT);
        CREATE TABLE inbox(card TEXT, revision TEXT, question TEXT, options TEXT, impact TEXT,
            origin TEXT, observed INTEGER, PRIMARY KEY(card,revision));
        CREATE TABLE decisions(card TEXT, revision TEXT, scope TEXT, answer TEXT, private_receipt TEXT,
            PRIMARY KEY(card,revision,private_receipt));
        CREATE TABLE metrics(name TEXT PRIMARY KEY, count INTEGER NOT NULL);
    """)


def count(db, name):
    db.execute("INSERT INTO metrics VALUES (?,1) ON CONFLICT(name) DO UPDATE SET count=count+1", (name,))


def card_key(repo, issue):
    return encode([repo, issue])


def thread_link(repo, kind, number):
    return f"fixture://repo/{repo}/{kind}/{number}"


def record(db, repo, card, kind, entity, data, at):
    return db.execute(
        "INSERT INTO history(source,at,kind,card,entity,data) VALUES (?,?,?,?,?,?)",
        (repo, at, kind, card, entity, encode(data)),
    ).lastrowid


def card_update(db, repo, issue, data, at):
    key = card_key(repo, issue)
    return record(db, repo, key, "card", key, {**data, "source_time": at}, at)


def comment(db, repo, issue, kind, number, comment_id, body, at, *, author="developer", permalink=None):
    key = encode([repo, kind, number, comment_id])
    thread = thread_link(repo, kind, number)
    data = {
        "body": body,
        "author": author,
        "thread": thread,
        "origin": permalink or f"{thread}#comment-{comment_id}",
    }
    return record(db, repo, card_key(repo, issue), "comment", key, data, at)


# All source consumers resolve versions with the same (source time, stable ID) order.
LATEST_HISTORY = """SELECT h.* FROM history h WHERE h.id=(
    SELECT v.id FROM history v WHERE v.kind=h.kind AND v.entity=h.entity
    ORDER BY v.at DESC,v.id DESC LIMIT 1)"""


def latest(db, kind, entity):
    count(db, "source_reads")
    return db.execute(
        "SELECT * FROM history WHERE kind=? AND entity=? ORDER BY at DESC,id DESC LIMIT 1", (kind, entity)
    ).fetchone()


def read_card(db, key):
    row = latest(db, "card", key)
    return json.loads(row["data"]) if row else None


def seed(db):
    with transaction(db):
        for issue in range(101, 111):
            repo, pr = 17, issue + 100
            key = card_key(repo, issue)
            db.execute("INSERT INTO configured VALUES (?,?)", (key, repo))
            link = thread_link(repo, "pr", pr)
            clause_text = "Verify AC2 with a targeted test on the candidate head."
            check = {
                "spec_revision": "S2",
                "clause_digest": digest(clause_text),
                "head": "H1" if issue == 107 else "H2",
                "ac": "AC2",
                "result": "pass",
                "url": f"{link}/checks/1",
                "available": True,
            }
            data = {
                "repo": repo,
                "issue": issue,
                "origin": thread_link(repo, "issue", issue),
                "spec_revision": "S2",
                "clauses": {
                    "AC2": {
                        "text": clause_text,
                        "url": f"fixture://spec/{issue}/S2#AC2",
                        "available": True,
                    }
                },
                "candidates": [{"number": pr, "head": "H2", "url": link, "checks": [check]}],
                "owner_question": None,
            }
            if issue == 110:
                data["owner_question"] = {
                    "revision": "Q1",
                    "question": "Should AC2 change?",
                    "options": ["Retain AC2", "Revise AC2"],
                    "impact": "A revision requires a new acceptance receipt.",
                }
            card_update(db, repo, issue, data, 0)


def evidence(card, ac):
    """Use only the requested clause and a reachable, same-head, AC-specific receipt."""
    if not card:
        return "unknown", "Card unavailable."
    candidates = card["candidates"]
    if len(candidates) != 1:
        links = [f"PR {pr['number']} {pr['head']} {pr['url']}" for pr in candidates]
        return "gap", "Select one candidate PR. Candidates: " + (", ".join(links) or "none")
    pr = candidates[0]
    clause = card["clauses"].get(ac) or {}
    clause_ref = clause.get("url") if clause.get("available") and clause.get("text") else None
    checks = [c for c in pr["checks"] if c.get("ac") == ac]
    detail = f"PR {pr['number']} {pr['url']} head {pr['head']}; SDD {card['spec_revision']} {clause_ref or '(clause unavailable)'}."
    current = [
        c
        for c in checks
        if c["head"] == pr["head"]
        and c.get("available")
        and c.get("url")
        and c.get("spec_revision") == card["spec_revision"]
        and c.get("clause_digest") == digest(clause.get("text") or "")
    ]
    receipts = encode(checks)
    if clause_ref and current and all(c["result"] == "pass" for c in current):
        return "ok", f"{detail} {ac} passed. Receipts: {receipts}"
    return "gap", f"{detail} Missing passing {ac} evidence for this version. Observed: {receipts}"


def board(db, view):
    if view not in ("projects", "custom"):
        raise ValueError("unknown board view")
    cards = []
    for row in db.execute(
        "SELECT c.card,p.data,p.observed FROM configured c LEFT JOIN projection p USING(card) ORDER BY c.card"
    ):
        data = json.loads(row["data"]) if row["data"] else None
        status, reason = evidence(data, "AC2")
        questions = [
            {**dict(q), "options": json.loads(q["options"])}
            for q in db.execute(
                """
            SELECT i.* FROM inbox i WHERE card=? AND NOT EXISTS
            (SELECT 1 FROM decisions d WHERE d.card=i.card AND d.revision=i.revision)
            ORDER BY revision""",
                (row["card"],),
            )
        ]
        if questions:
            status, reason = "owner", questions[0]["question"]
        requests = [
            dict(r)
            for r in db.execute(
                """
            SELECT r.key,r.state,r.revision,r.origin,coalesce(p.reason,r.reason) AS reason,
                   p.permalink,d.binding AS reviewed_version
            FROM requests r LEFT JOIN publications p USING(key)
            LEFT JOIN drafts d ON d.key=r.key AND d.generation=coalesce(p.generation,r.generation)
            WHERE r.card=? ORDER BY r.key""",
                (row["card"],),
            )
        ]
        pending = [r for r in requests if r["state"] == "needs_recheck"]
        if pending and not questions:
            status, reason = "needs_recheck", pending[0]["reason"]
        cards.append(
            {
                "card_key": json.loads(row["card"]),
                "observed": row["observed"],
                "status": status,
                "reason": reason,
                "questions": questions,
                "source": data,
                "requests": requests,
            }
        )
    return cards


def summary(db):
    cards = board(db, "projects")
    return {
        "counts": {
            s: sum(c["status"] == s for c in cards)
            for s in sorted({"owner", "gap", "ok", "unknown"}.union(c["status"] for c in cards))
        },
        "exceptions": sorted((c for c in cards if c["status"] != "ok"), key=lambda c: c["status"] != "owner"),
    }
