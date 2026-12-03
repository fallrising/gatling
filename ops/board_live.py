"""Read back one Grok board pilot request on GitHub. All network calls are GETs."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from grok_ack import HEADERS, OWNER, REPO, inspect


def sha256(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def links(body):
    return {url.rstrip(".,;:。；，、") for url in re.findall(r"https://[^\s<>()\[\]`，。；、]+", body)}


def pinned_source(url):
    # The request manifest supplies immutable in-repository blob links.
    match = re.fullmatch(
        r"https://github\.com/"
        + re.escape(REPO)
        + r"/blob/([0-9a-f]{40})/([A-Za-z0-9_./-]+)(?:#L([1-9]\d*))?",
        url,
    )
    if not match or any(part in ("", ".", "..") for part in match[2].split("/")):
        raise ValueError("expected an immutable Gatling source link")
    blob = github(f"repos/{REPO}/contents/{match[2]}?ref={match[1]}")
    if blob["type"] != "file" or blob["encoding"] != "base64":
        raise ValueError("unexpected GitHub source format")
    content = base64.b64decode(blob["content"]).decode("utf-8")
    if match[3]:
        lines = content.splitlines()
        line = int(match[3])
        if line > len(lines):
            raise ValueError("missing SDD clause")
        return lines[line - 1]
    return content


def review_evidence(request, clause, receipt):
    expected = {
        "repo": REPO,
        "candidate_pr": request["request_key"][2],
        "head": request["head"],
        "sdd": request["sdd"],
        "criterion": "AC2",
        "exit_code": 0,
    }
    if not clause.startswith("| AC2 |") or any(receipt.get(k) != v for k, v in expected.items()):
        raise ValueError("AC2 evidence does not match the pinned candidate and SDD")
    cases = {
        f"test_board_assistant.{arm}.{name}"
        for arm in ("EventAcceptance", "PollAcceptance")
        for name in (
            "test_ac2_bound_reply_in_original_thread",
            "test_ac2_evidence_gaps",
            "test_ac2_changed_clause_needs_its_own_receipt",
        )
    }
    passed = {m[1] for line in receipt["output"] if (m := re.fullmatch(r"\S+ \(([^)]+)\) \.\.\. ok", line))}
    if (
        not cases.issubset(passed)
        or not cases.issubset(receipt["command"])
        or receipt["output"][-1:] != ["OK"]
    ):
        raise ValueError("named AC2 test results are incomplete")
    return {
        "criterion": "AC2",
        "scope": "offline_candidate_tests",
        "tests_passed": len(cases),
        "sdd": request["sdd"],
        "receipt": request["evidence"],
        "tested_head": receipt["head"],
    }


def observe(request, comments, pr, owner_receipt=None):
    repo_id, kind, number, trigger = request["request_key"]
    if request["repo"] != REPO or kind != "pr" or min(repo_id, number, trigger) < 1:
        raise ValueError("invalid pilot request")
    thread = f"https://github.com/{REPO}/pull/{number}"
    origin = f"{thread}#issuecomment-{trigger}"
    result = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "request_key": request["request_key"],
        "origin": origin,
        "expected_head": request["head"],
        "observed_head": pr["head"]["sha"],
        "platform_submission_count": "unknown",
        "public_reply": None,
        "related_comments": [],
        "status": "needs_recheck",
    }
    if (pr["base"]["repo"]["id"], pr["number"], pr["html_url"]) != (repo_id, number, thread):
        return {**result, "reason": "GitHub returned a different repository or thread"}
    original = next((c for c in comments if c["id"] == trigger), None)
    if (
        not original
        or original["html_url"] != origin
        or original["user"]["login"] != OWNER
        or not original["body"].startswith("/ask-grok ")
        or sha256(original["body"]) != request["trigger_sha256"]
        or original["updated_at"] != request["trigger_updated_at"]
    ):
        return {**result, "reason": "Original mention missing or revised"}
    # Acknowledgements alone cannot close a board question. Retain even malformed
    # coordination replies if either the token or the original comment identifies it.
    token = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(request["probe"]) + r"(?![A-Za-z0-9_-])")
    related = []
    for c in comments:
        lines = (c["body"] or "").splitlines()
        if (
            c["id"] <= trigger
            or c["user"]["login"] != OWNER
            or not lines
            or lines[0] not in HEADERS
            or c["html_url"] != f"{thread}#issuecomment-{c['id']}"
        ):
            continue
        if token.search(c["body"]) or origin in links(c["body"]):
            related.append(c)
    result["related_comments"] = [c["html_url"] for c in related]
    if pr["head"]["sha"] != request["head"]:
        return {**result, "reason": "Candidate head changed"}
    if not related:
        return {**result, "status": "awaiting_public_reply", "reason": "No correlated public answer visible"}
    if len(related) != 1:
        return {**result, "reason": "Multiple correlated public comments"}
    reply = related[0]
    if reply["body"].splitlines()[0] != "Grok Bot 協調回覆":
        return {**result, "reason": "Acknowledgement observed; coordination answer missing"}
    parsed = inspect([original, reply], number, trigger, request["probe"])
    if parsed["public_status"] != "public_reply_observed":
        return {**result, "reason": "Incomplete reply identity or observation fields"}
    body = reply["body"]
    body_hash = sha256(body)
    result.update(
        public_reply=reply["html_url"],
        public_body_sha256=body_hash,
        posted_at=reply["created_at"],
        public_updated_at=reply["updated_at"],
    )
    has_head = re.search(r"(?<![0-9a-fA-F])" + re.escape(request["head"]) + r"(?![0-9a-fA-F])", body)
    if not has_head or not {request["sdd"], request["evidence"]}.issubset(links(body)):
        return {**result, "reason": "Answer does not cite the pinned head, clause and named test receipt"}
    if owner_receipt is None:
        return {**result, "status": "awaiting_owner_receipt", "reason": "Exact approved body unverified"}
    expected = {
        "origin": origin,
        "destination": thread,
        "head": request["head"],
        "trigger_sha256": request["trigger_sha256"],
        "approved_body_sha256": body_hash,
    }
    if (
        type(owner_receipt.get("cards_approved")) is not int
        or owner_receipt.get("cards_approved") != 1
        or owner_receipt.get("ac2_scope_reviewed") is not True
        or any(owner_receipt.get(k) != v for k, v in expected.items())
    ):
        return {**result, "reason": "Owner's private approval record differs from the public answer or scope"}
    return {**result, "status": "confirmed", "approval_evidence": "owner_attestation"}


def github(endpoint, paginate=False):
    cmd = ["gh", "api", "--method", "GET"]
    if paginate:
        cmd += ["--paginate", "--slurp"]
    data = json.loads(subprocess.check_output([*cmd, endpoint], text=True, timeout=90))
    return [c for page in data for c in page] if paginate else data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--owner-receipt", type=Path, help="KC's local, private approval record")
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text())
        approval = json.loads(args.owner_receipt.read_text()) if args.owner_receipt else None
        if args.owner_receipt and not isinstance(approval, dict):
            raise ValueError("owner receipt must be an object")
        number = request["request_key"][2]
        if request["repo"] != REPO or type(number) is not int or number < 1:
            raise ValueError("invalid request destination")
        evidence = review_evidence(
            request, pinned_source(request["sdd"]), json.loads(pinned_source(request["evidence"]))
        )
        comments = github(f"repos/{REPO}/issues/{number}/comments?per_page=100", paginate=True)
        pr = github(f"repos/{REPO}/pulls/{number}")  # reread current head after the public thread
        result = observe(request, comments, pr, approval)
        result["evidence"] = evidence
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "readback_unavailable", "reason": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "confirmed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
