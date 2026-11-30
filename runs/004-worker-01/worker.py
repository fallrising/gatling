"""Single-host worker for experiment 004. Run from a Gatling checkout."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

REPO = "fallrising/gatling"
THREAD = f"repos/{REPO}/issues/14/comments"
SHA = "60b91a865b41ab1c6370a6ec73657da20af1b80c"
ORDER = f"approve gatling-004-b-01 {SHA}"
CLAIM = "gatling-004-b-01 claimed"
END = "gatling-004-b-01 receipt"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops"))
from receiver_prompt import receiver_prompt


def command(args, cwd=None, timeout=90, check=True):
    return subprocess.run(args, cwd=cwd, timeout=timeout, check=check, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def comments():
    bodies = []
    page = 1
    while True:
        response = command(["gh", "api", f"{THREAD}?per_page=100&page={page}"])
        items = json.loads(response.stdout)
        bodies.extend(item["body"] for item in items if item["user"]["login"] == "fallrising")
        if len(items) < 100:
            return bodies
        page += 1


def post(body):
    command(["gh", "api", THREAD, "-f", "body=" + body])


def execute():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        command(["git", "clone", "--quiet", "--no-local", "--no-checkout", str(ROOT), str(work)])
        command(["git", "checkout", "--detach", SHA], work)
        head = command(["git", "rev-parse", "HEAD"], work).stdout.strip()
        if head != SHA:
            raise ValueError("checkout mismatch")
        answer = Path(tmp) / "answer"
        prompt = ("Read this checkout using git rev-parse HEAD. Reply with just the full "
                  "commit SHA after running python3 -m unittest discover -s runs/001-handoff-03 "
                  "and python3 tools/check_runs.py. Report failure instead if either fails.")
        agent = command(["codex", "exec", "--sandbox", "read-only", "--ephemeral",
                         "-o", str(answer), receiver_prompt(prompt)], work, timeout=600, check=False)
        verified = (agent.returncode == 0 and answer.is_file()
                    and answer.read_text().strip() == head)
        lines = [f"head {head}", f"codex exit={agent.returncode} verified_head={verified}"]
        passed = verified
        for args in (["python3", "--version"],
                     ["python3", "-m", "unittest", "discover", "-s", "runs/001-handoff-03",
                      "-p", "test_*.py", "-v"], ["python3", "tools/check_runs.py"]):
            result = command(args, work, check=False)
            lines.extend([" ".join(args), result.stdout.strip(), f"exit={result.returncode}"])
            passed = passed and result.returncode == 0
        return ("PASS" if passed else "FAIL") + "\n" + "\n".join(lines)


def save(state, value):
    tmp = state.with_suffix(".tmp")
    tmp.write_text(value)
    tmp.replace(state)


def tick(state):
    bodies = comments()
    if ORDER not in bodies:
        return False
    if any(body.startswith(END + "\n") for body in bodies):
        return True
    if state.exists():
        receipt = state.read_text()
    elif CLAIM in bodies:
        receipt = "BLOCKED: prior claim exists; inspect worker before issuing a new dispatch"
    else:
        # Persist ambiguity before either the remote claim or the process launch.
        receipt = "BLOCKED: interrupted after local claim; inspect worker before retry"
        save(state, receipt)
        post(CLAIM)
        try:
            receipt = execute()
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            receipt = "BLOCKED: " + type(err).__name__
            print(receipt, file=sys.stderr, flush=True)
        save(state, receipt)
    post(END + "\n\n```text\n" + receipt + "\n```")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    state = Path.home() / ".local/state/gatling/004-b-01"
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with state.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        login = command(["gh", "api", "user", "--jq", ".login"]).stdout.strip()
        if login != "fallrising":
            sys.exit("Experiment 004 requires the designated GitHub identity")
        while True:
            try:
                if tick(state) or args.once:
                    return
            except (OSError, subprocess.SubprocessError, ValueError) as err:
                print(type(err).__name__, file=sys.stderr, flush=True)
                if args.once:
                    raise
            time.sleep(30)


if __name__ == "__main__":
    main()
