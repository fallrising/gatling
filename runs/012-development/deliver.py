"""Pinned, one-shot delivery for issue 29. Run from the trusted checkout."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops"))
import workspace
from receiver_prompt import receiver_prompt

REPO = "fallrising/gatling"
BRANCH = "lab/012-development"
ISSUE = 29
RUN = Path("runs/012-development")
MODEL = "gpt-6.2-sol"
FILES = ("solution.py", "test_solution.py")

TEST_OUTPUT_BYTES = 128 * 1024
TEST_ADDRESS_SPACE = 192 * 1024 * 1024
TEST_CPU_SECONDS = 5
TEST_WALL_SECONDS = 30
TEST_TMP_BYTES = 16 * 1024 * 1024


def output(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=90).strip()


def sandbox(folder, *args):
    # Set process limits inside the namespace, after bwrap has created its supervisor.
    cmd = ["bwrap", "--die-with-parent", "--unshare-all", "--cap-drop", "ALL",
           "--new-session", "--clearenv", "--ro-bind", "/usr", "/usr",
           "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
           "--proc", "/proc", "--dev", "/dev", "--size", str(TEST_TMP_BYTES), "--tmpfs", "/tmp",
           "--ro-bind", str(folder), "/case", "--chdir", "/case",
           "/usr/bin/prlimit", f"--as={TEST_ADDRESS_SPACE}", f"--cpu={TEST_CPU_SECONDS}",
           "--nproc=1", f"--fsize={TEST_OUTPUT_BYTES + 1}", "--", "/usr/bin/python3", "-B", *args]
    with tempfile.TemporaryFile() as capture:
        completed = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=capture,
                                   stderr=subprocess.STDOUT, timeout=TEST_WALL_SECONDS)
        capture.seek(0)
        data = capture.read(TEST_OUTPUT_BYTES + 1)
    if len(data) > TEST_OUTPUT_BYTES:
        raise ValueError("sandbox output limit exceeded")
    if completed.returncode:
        sys.stderr.write(data.decode(errors="replace"))
        completed.check_returncode()
    return data.decode(errors="replace").strip()


def generate(prompt=None, destination=RUN):
    if prompt is None:
        prompt = (ROOT / "cases/C002-mkfk-committed-fetch.md").read_text() + """
Produce two Python files as JSON. solution.py exports committed_fetch(local, hw, offset).
Success is a dictionary with keys records and next_offset; failure is the exact string
OFFSET_OUT_OF_RANGE. test_solution.py uses unittest and imports from solution. Cover the seven
examples and check input preservation. No external dependencies. No tools, no delegation."""

    schema = dict(type="object", additionalProperties=False, required=list(FILES),
                  properties={key: {"type": "string"} for key in FILES})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "schema").write_text(json.dumps(schema))
        cmd = ["timeout", "-k", "5", "180", "codex", "exec", "--ignore-user-config",
               "--ignore-rules", "--ephemeral", "--sandbox", "read-only", "--skip-git-repo-check",
               "--model", MODEL, "--output-schema", str(folder / "schema"), "-o", str(folder / "answer")]
        for feature in ("apps", "plugins", "shell_tool", "unified_exec", "code_mode_host"):
            cmd.extend(["--disable", feature])
        subprocess.run(cmd + ["-"], input=receiver_prompt(prompt), text=True, cwd=folder, check=True)
        answer = json.loads((folder / "answer").read_text())
    if set(answer) != set(FILES) or not all(isinstance(s, str) and 0 < len(s) < 32000 for s in answer.values()):
        raise ValueError("unexpected output")
    for name in FILES:
        with (destination / name).open("x") as f:
            f.write(answer[name].rstrip() + "\n")


UNITTEST = ("import unittest,sys; suite=unittest.defaultTestLoader.discover('.', 'test_solution.py'); "
                       "assert suite.countTestCases() > 0; r=unittest.TextTestRunner(verbosity=2).run(suite); "
                       "sys.exit(0 if r.wasSuccessful() and not r.skipped else 1)")


def build(source):
    if workspace.git(Path.cwd(), "rev-parse", "HEAD") != source:
        raise ValueError("builder HEAD mismatch")
    generate()
    for args in [("-c", UNITTEST), ("acceptance.py",)]:
        print(sandbox((Path.cwd() / RUN), *args), flush=True)
    output("git", "add", "--", *(str(RUN / name) for name in FILES))
    staged = output("git", "diff", "--cached", "--name-only").splitlines()
    if sorted(staged) != sorted(str(RUN / name) for name in FILES):
        raise ValueError("unexpected staged paths")
    output("git", "-c", "user.name=Codex", "-c", "user.email=codex@localhost",
           "commit", "-m", "feat: implement and test C002 committed fetch")
    head = output("git", "rev-parse", "HEAD")
    output("git", "push", "origin", "HEAD:refs/heads/" + BRANCH)
    existing = json.loads(output("gh", "pr", "list", "-R", REPO, "--base", "main", "--head", BRANCH,
                                 "--state", "open", "--json", "url"))
    url = existing[0]["url"] if existing else output("gh", "pr", "create", "-R", REPO, "--draft",
            "--head", BRANCH, "--base", "main", "--title", "012｜工單 C002 自動開發交付",
            "--body", f"Refs #{ISSUE}. Independent C002 oracle and worker tests passed on hzv. Implementation head: {head}")
    pr = json.loads(output("gh", "pr", "view", url, "--json", "isDraft,baseRefName,headRefOid"))
    if pr != {"isDraft": True, "baseRefName": "main", "headRefOid": head}:
        raise ValueError("draft PR readback mismatch")
    print(url, head, flush=True)


def await_order(source):
    expected = "develop C002 " + source
    for _ in range(60):
        for page in range(1, 101):
            rows = json.loads(output("gh", "api", f"repos/{REPO}/issues/{ISSUE}/comments?per_page=100&page={page}"))
            for row in rows:
                if (row["user"]["login"] == "fallrising" and row["author_association"] == "OWNER"
                        and row["body"] == expected and row["created_at"] == row["updated_at"]):
                    return row["id"]
            if len(rows) < 100:
                break
        time.sleep(10)
    raise TimeoutError("no matching approval")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["listen", "build"])
    parser.add_argument("source")
    args = parser.parse_args()
    if workspace.git(ROOT, "rev-parse", "HEAD") != args.source:
        raise SystemExit("trusted launcher version mismatch")
    if args.action == "build":
        build(args.source)
    else:
        order = await_order(args.source)
        record = workspace.run(ROOT, Path.home()/".local/state/gatling/workspaces",
                               "012-c002", args.source, BRANCH,
                               [sys.executable, "-B", str(Path(__file__).resolve()), "build", args.source])
        body = f"012-c002 / approval {order} / {record['status']} / {record.get('head')}"
        if record["status"] == "removed":
            body += "\n" + output("gh", "pr", "view", BRANCH, "-R", REPO, "--json", "url", "--jq", ".url")
        output("gh", "issue", "comment", str(ISSUE), "-R", REPO, "--body", body)
        raise SystemExit(0 if record["status"] == "removed" else 1)
