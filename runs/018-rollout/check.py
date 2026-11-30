"""Check one rollout against all of its source and comparison issues."""
import argparse
import json
import subprocess

REPO = "fallrising/gatling"


def comments(issue):
    out = subprocess.check_output(["gh", "api", "--paginate", f"repos/{REPO}/issues/{issue}/comments?per_page=100",
                                   "--jq", ".[] | @json"], text=True)
    return [c for line in out.splitlines() if (c := json.loads(line))["user"]["login"] == "fallrising"]


def check(host, source, legacy, reference, status, verify, old_status):
    issues = {n: comments(n) for n in {source, legacy, *reference}}
    summary = {}
    for name, target, marker, expected in (
        ("status", source, f"mobile-{status}", "ActiveState=active"),
        ("verify", source, f"job-mobile-{verify}", "PASS · "),
        ("legacy_status", legacy, f"mobile-{old_status}", "ActiveState=active"),
    ):
        first = f"Gatling {host} / {marker}"
        found = [(number, row) for number, rows in issues.items() for row in rows
                 if row["body"].splitlines()[:1] == [first]]
        if len(found) != 1 or found[0][0] != target or expected not in found[0][1]["body"]:
            raise ValueError(f"{name}: expected one passing receipt on #{target}, got {[(n,r['id']) for n,r in found]}")
        summary[name] = found[0][1]["html_url"]
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    for key in ["source", "legacy", "status", "verify", "old_status"]:
        parser.add_argument(key, type=int)
    parser.add_argument("reference", nargs="+", type=int)
    print(json.dumps(check(**vars(parser.parse_args()))))
