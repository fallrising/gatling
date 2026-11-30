"""Inspect public Gatling PR comments. No credentials beyond gh read access are required."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

REPO = "fallrising/gatling"
OWNER = "fallrising"
HEADERS = {"Grok Bot 收件確認", "Grok Bot 協調回覆"}
FIELDS = ("識別碼", "觸發留言", "事件類型", "實際喚醒來源", "觀測時間")


def inspect(comments, pr, trigger, probe):
    base = f"https://github.com/{REPO}/pull/{pr}#issuecomment-"
    trigger_url = base + str(trigger)
    boundary = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(probe) + r"(?![A-Za-z0-9_-])")
    original = next((c for c in comments if c["id"] == trigger and c["html_url"] == trigger_url), None)
    if (not original or original["user"]["login"] != OWNER or not boundary.search(original["body"])
            or original["body"].splitlines()[0] in HEADERS):
        raise ValueError("trigger, owner or probe ID does not match")
    acknowledgements = []
    incomplete = []
    for comment in comments:
        lines = (comment["body"] or "").splitlines()
        if (not lines or lines[0] not in HEADERS or comment["user"]["login"] != OWNER
                or comment["id"] <= trigger or comment["html_url"] != base + str(comment["id"])):
            continue
        values = {}
        for line in lines[1:]:
            field = re.fullmatch(r"\s*(?:[-*]\s+)?([^:：]+)[:：]\s*(.+?)\s*", line)
            if field and field[1] in FIELDS:
                values.setdefault(field[1], []).append(field[2].strip("`"))
        if values.get("識別碼") != [probe] or values.get("觸發留言") != [trigger_url]:
            continue
        if not all(len(values.get(key, [])) == 1 and values[key][0].strip() for key in FIELDS):
            incomplete.append(comment["html_url"])
            continue
        acknowledgements.append(dict(url=comment["html_url"], event=values["事件類型"][0],
                                     reported_wake=values["實際喚醒來源"][0],
                                     reported_time=values["觀測時間"][0], posted_at=comment["created_at"]))
    status = "not_observed"
    if len(acknowledgements) > 1:
        status = "multiple_public_replies"
    elif acknowledgements:
        status = "public_reply_observed"
    elif incomplete:
        status = "incomplete_public_reply"
    return dict(probe=probe, trigger=trigger_url, public_status=status, replies=acknowledgements,
                incomplete=incomplete, checked_at=datetime.now(timezone.utc).isoformat())


def delivery_readback(comments, observation, outcome):
    """Compare a correlated coordination reply with a recorded successful delivery."""
    issue = outcome["issue"]
    source = f"https://github.com/{REPO}/issues/{issue}#issuecomment-"
    expected = {key: outcome[key] for key in ("approval", "receipt", "delivery_pr")}
    for field in ("approval", "receipt"):
        if not re.fullmatch(re.escape(source) + r"[1-9][0-9]*", expected[field]):
            raise ValueError(f"invalid delivery evidence: {field}")
    if expected["approval"] == expected["receipt"] or not re.fullmatch(
            rf"https://github\.com/{REPO}/pull/[1-9][0-9]*", expected["delivery_pr"]):
        raise ValueError("invalid delivery evidence")

    if observation["public_status"] != "public_reply_observed" or observation["incomplete"]:
        return {"status": "awaiting_unique_reply"}
    url = observation["replies"][0]["url"]
    body = next(c["body"] for c in comments if c["html_url"] == url)
    if body.splitlines()[0] != "Grok Bot 協調回覆":
        return {"status": "ack_only", "reply": url}
    links = {link.rstrip(".,;") for link in re.findall(r"https?://[^\s<>\[\]()`，。；、]+", body)}
    missing = [key for key, link in expected.items() if link not in links]
    return {"status": "missing_links" if missing else "ready_for_content_review",
            "reply": url, "missing": missing}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("trigger", type=int, help="original GitHub comment ID")
    parser.add_argument("probe")
    parser.add_argument("--delivery-run", type=Path, help="run.json of a known successful development job")
    args = parser.parse_args()
    if min(args.pr, args.trigger) < 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.probe):
        parser.error("invalid PR, comment or probe ID")
    data = subprocess.check_output(["gh", "api", "--paginate",
                                    f"repos/{REPO}/issues/{args.pr}/comments?per_page=100",
                                    "--jq", ".[] | @json"], text=True, timeout=90)
    comments = [json.loads(line) for line in data.splitlines()]
    result = inspect(comments, args.pr, args.trigger, args.probe)
    if args.delivery_run:
        outcome = json.loads(args.delivery_run.read_text())["outcome"]
        result["delivery"] = delivery_readback(comments, result, outcome)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
