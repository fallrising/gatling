"""Inspect public Gatling PR comments. No credentials beyond gh read access are required."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess

REPO = "fallrising/gatling"
OWNER = "fallrising"
HEADERS = {"Grok Bot 收件確認", "Grok Bot 協調回覆"}
FIELDS = ("識別碼", "觸發留言", "事件類型", "實際喚醒來源", "觀測時間")


def reply_fields(lines):
    values = {}
    for line in lines[1:]:
        field = re.fullmatch(r"\s*(?:[-*]\s+)?([^:：]+)[:：]\s*(.+?)\s*", line)
        if field:
            name = "實際喚醒來源" if field[1] == "喚醒來源" else field[1]
            if name in FIELDS:
                values.setdefault(name, []).append(field[2].strip("`"))
    return values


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
        values = reply_fields(lines)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("trigger", type=int, help="original GitHub comment ID")
    parser.add_argument("probe")
    args = parser.parse_args()
    if min(args.pr, args.trigger) < 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.probe):
        parser.error("invalid PR, comment or probe ID")
    data = subprocess.check_output(["gh", "api", "--paginate",
                                    f"repos/{REPO}/issues/{args.pr}/comments?per_page=100",
                                    "--jq", ".[] | @json"], text=True, timeout=90)
    print(json.dumps(inspect([json.loads(line) for line in data.splitlines()],
                             args.pr, args.trigger, args.probe), ensure_ascii=False))


if __name__ == "__main__":
    main()
