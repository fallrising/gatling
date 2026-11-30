"""Trusted admission and delivery for version 1 pure-Python work packages."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs/005-queue-01"))
sys.path.insert(0, str(ROOT / "runs/012-development"))
import dispatch
import deliver
import oracle
import workspace

STATE = Path.home() / ".local/state/gatling/development"
AUTHORIZED_REPO = "fallrising/gatling"
FIELDS = {"version", "kind", "repo", "issue", "source_sha", "spec", "acceptance", "entrypoint"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(package):
    check(isinstance(package, dict) and set(package) == FIELDS, "unexpected package fields")
    check(type(package["version"]) is int and package["version"] == 1, "unsupported version")
    check(package["kind"] == "python-function" and package["repo"] == AUTHORIZED_REPO, "unsupported workload")
    check(type(package["issue"]) is int and 0 < package["issue"] < 2**31, "invalid issue")
    for field, pattern in (
        ("source_sha", r"[a-f0-9]{40}"),
        ("entrypoint", r"[a-z][a-z0-9_]{0,63}"),
        ("spec", r"cases/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.md"),
        ("acceptance", r"(?:runs/[A-Za-z0-9_-]+/acceptance\.(?:py|json)|cases/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.json)"),
    ):
        check(isinstance(package[field], str) and len(package[field]) <= 256
              and re.fullmatch(pattern, package[field]), f"invalid {field}")


def digest(package):
    validate(package)
    return hashlib.sha256(json.dumps(package, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_job(job):
    check(set(job) == {"id", "package"}, "invalid job")
    expected = digest(job["package"])
    check(job["id"] == expected, "job ID mismatch")


def api(package, tail, *args):
    return json.loads(deliver.output("gh", "api", f"repos/{package['repo']}/{tail}", *args))


def publish_local(root, group, key, value):
    folder = root / group
    folder.mkdir(exist_ok=True, mode=0o700)
    dispatch.publish(root, folder / key, value)
    return json.loads((folder / key).read_text())


def restore_admission(root, decision):
    if decision["status"] == "accepted":
        job = decision["job"]
        key = job["id"]
        if (root / "receipts" / key).exists():
            return
        publish_local(root, "approvals", key, {"comment_id": decision["comment_id"], "url": decision["url"]})
        if not (root / "receipts" / key).exists():
            dispatch.enqueue(root, job, validate_job)


def issue_package(issue, host):
    item = api({"repo": AUTHORIZED_REPO}, f"issues/{issue}")
    check(item["user"]["login"] == "fallrising" and item["state"] == "open" and not item["locked"]
          and "pull_request" not in item and
          {x["name"] for x in item["labels"] if x["name"].startswith("gatling:")} == {"gatling:" + host},
          "invalid development issue")
    check(isinstance(item["body"], str) and len(item["body"]) <= 8192, "invalid issue body")
    try:
        package = json.loads(item["body"])
    except (ValueError, RecursionError):
        raise ValueError(
            f"工單 #{issue} 的正文無法解析成工作包 JSON。"
            f"請改成 v1 工作包的單層 JSON 物件，再新增 `preflight {host}` 留言取得新的批准指令。"
        ) from None
    validate(package)
    check(package["issue"] == issue, "package references another issue")
    return package


def delivery_needs_readback(root, key):
    workspace_record = load_terminal(root / "workspaces" / key / "receipt.json")
    return isinstance(workspace_record, dict) and workspace_record.get("status") == "removed"


def repeat_reply(root, job, host):
    key = job["id"]
    issue = job["package"]["issue"]
    url = f"https://github.com/{AUTHORIZED_REPO}/issues/{issue}"
    pointer = load_terminal(root / "approvals" / key)
    receipt = root / "receipts" / key
    if not receipt.exists() and pointer is None and not (root / "jobs" / key).exists():
        # Admission can stop after persisting the decision but before writing its pointer.
        pointer = accepted_decision(root, key)
        if pointer is None:
            return None
    status = "處理中"
    link = url
    if receipt.exists():
        status = "已有結案紀錄，請查操作台"
        saved = load_terminal(receipt)
        if isinstance(saved, dict) and saved.get("job") == job:
            record = load_terminal(root / "reconciled" / key) or saved
            result = record.get("result") if isinstance(record, dict) else None
            if isinstance(result, str):
                match = re.fullmatch(
                    rf"PASS [0-9a-f]{{40}} https://github\.com/{AUTHORIZED_REPO}/pull/[1-9][0-9]* "
                    rf"({re.escape(url)}#issuecomment-[1-9][0-9]*)", result)
                if match:
                    status, link = "PASS", match[1]
                elif result.startswith("BLOCKED:"):
                    status = "交付待對帳" if delivery_needs_readback(root, key) else "BLOCKED"
    original = ""
    if isinstance(pointer, dict) and type(pointer.get("comment_id")) is int:
        original = f" 原批准：{url}#issuecomment-{pointer['comment_id']}。"
    return (f"{host} 已收到相同工作包 `{key}`，此次重送沒有新增執行。"
            f"收到留言時的狀態：{status}。{original} 請在原工單核對結果：{link}")


def admit(issue, host, comment, root=STATE):
    words = comment["body"].split()
    if len(words) < 2 or words[:2] != ["develop", host]:
        return
    cid = comment["id"]
    check(type(cid) is int and cid > 0, "invalid approval comment")
    path = root / "decisions" / str(cid)
    if not path.exists():
        record = {"comment_id": cid, "issue": issue, "host": host, "login": comment["user"]["login"],
                  "user_id": comment["user"].get("id"), "association": comment.get("author_association"),
                  "created_at": comment["created_at"], "updated_at": comment["updated_at"],
                  "url": f"https://github.com/{AUTHORIZED_REPO}/issues/{issue}#issuecomment-{cid}",
                  "observed_at": dispatch.now(), "launcher_sha": workspace.git(ROOT, "rev-parse", "HEAD")}
        try:
            match = re.fullmatch(r"develop [a-z0-9-]{1,40} ([0-9a-f]{64})", comment["body"])
            check(match is not None, "invalid development command")
            key = match[1]
            record["package_sha256"] = key
            check(record["login"] == "fallrising" and record["association"] == "OWNER"
                  and record["updated_at"] == record["created_at"], "invalid approval identity or edited comment")
            package = issue_package(issue, host)
            observed = digest(package)
            if observed != key:
                record["observed_package_sha256"] = observed
                raise ValueError(
                    f"這次核准未入列。留言指定的摘要是 {key}，接單時讀到的工作包摘要是 {observed}。\n"
                    f"工單 #{issue} 用於請 {host} 依 {package['spec']} 實作 {package['entrypoint']}；"
                    f"讀到的 source SHA 是 {package['source_sha']}，驗收檔是 {package['acceptance']}。\n"
                    f"若仍要執行，請先對原工單最新版重跑 preflight，確認規格與案例；"
                    f"再於原工單新增 develop {host} 加上預檢輸出的完整摘要。"
                    "成功時 worker 將回貼 Draft PR 與驗收收據，失敗時回貼 BLOCKED。"
                    f" 原核准留言：{record['url']}"
                )
            job = {"id": key, "package": package}
            reply = repeat_reply(root, job, host)
            if reply is None:
                record.update(status="accepted", job=job)
            else:
                record.update(status="duplicate", reply=reply)
        except ValueError as exc:
            record.update(status="rejected", reason=str(exc))
        decision = publish_local(root, "decisions", str(cid), record)
    else:
        decision = json.loads(path.read_text())
    check(decision["issue"] == issue and decision["host"] == host, "approval source mismatch")
    if decision["status"] == "rejected":
        raise ValueError(decision["reason"])
    if decision["status"] == "duplicate":
        return decision["reply"]
    restore_admission(root, decision)


def blob_id(repo, source, name):
    entry = workspace.git(repo, "ls-tree", source, "--", name).split("\t")
    check(len(entry) == 2 and entry[1] == name and entry[0].startswith("100644 blob "), f"expected regular file at {source}: {name}")
    oid = entry[0].split()[2]
    check(int(workspace.git(repo, "cat-file", "-s", oid)) <= 128 * 1024, "input too large")
    return oid


def blob(repo, source, name):
    return workspace.git(repo, "cat-file", "blob", blob_id(repo, source, name))


def target(package):
    key = digest(package)
    return f"jobs/develop-{package['issue']}-{key[:16]}", Path("deliveries") / str(package["issue"]) / key[:16]


def verify_source(repo, p):
    check(workspace.git(repo, "remote", "get-url", "origin") in {
        "git@github.com:" + p["repo"] + ".git", "https://github.com/" + p["repo"] + ".git"},
          "source repo mismatch")
    head = workspace.git(repo, "ls-remote", "--exit-code", "--heads", "origin", "refs/heads/main").split()[0]
    workspace.git(repo, "fetch", "--quiet", "--no-write-fetch-head", "origin", head)
    status = subprocess.run(["git", "merge-base", "--is-ancestor", p["source_sha"], head], cwd=repo, timeout=120)
    check(status.returncode == 0, f"source commit is unavailable or outside main at {head}")
    return head


def inputs(repo, p):
    source = p["source_sha"]
    spec = blob(repo, source, p["spec"])
    check(spec.strip(), f"empty specification: {p['spec']}")
    oid = blob_id(repo, source, p["acceptance"])
    acceptance = workspace.git(repo, "cat-file", "blob", oid)
    return spec, oid, oracle.select(p, oid, acceptance)


def preflight(p):
    key = digest(p)
    head = verify_source(ROOT, p)
    spec, oid, cases = inputs(ROOT, p)
    return {"package": key, "issue": p["issue"], "repo": p["repo"], "source_sha": p["source_sha"],
            "observed_main": head, "spec": p["spec"], "entrypoint": p["entrypoint"],
            "acceptance": p["acceptance"], "oracle_blob": oid, "cases": len(cases),
            "purpose": spec.strip().splitlines()[0].lstrip("# ").strip()[:180]}


def mobile_preflight(issue, host):
    url = f"https://github.com/{AUTHORIZED_REPO}/issues/{issue}"
    try:
        p = issue_package(issue, host)
        result = preflight(p)
    except (ValueError, RecursionError) as exc:
        return (f"預檢 BLOCKED · {host} · {url}\n{str(exc)[:400]}\n"
                f"請修正工單內容後新增一則 `preflight {host}` 留言重新檢查。這次沒有入列。")
    source = f"https://github.com/{AUTHORIZED_REPO}/blob/{p['source_sha']}"
    return (f"預檢完成 · {host} · {url}\n\n"
            f"規格標題：{result['purpose']}\n"
            f"若批准，{host} 會依[固定版本規格]({source}/{p['spec']}) 實作 `{p['entrypoint']}`，"
            f"並執行[驗收檔]({source}/{p['acceptance']}) 的 {result['cases']} 個案例。\n"
            f"來源版本：`{p['source_sha']}`。本次僅預檢。\n\n"
            f"若同意，請在本工單新增一則留言，完整複製下列一行：\n"
            f"```text\ndevelop {host} {result['package']}\n```\n"
            "worker 完成後會在這裡回貼 Draft PR 與驗收收據，遇阻則回貼 BLOCKED。")


BUILD_STAGES = ("generate", "unittest", "oracle", "push")


@contextmanager
def build_stage(key, stage):
    folder = STATE / "build-stage"
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / key
    workspace.save(path, {"package": key, "stage": stage})
    yield
    # Clear only after success. A killed builder leaves its last active operation.
    workspace.save(path, {"package": key, "stage": None})


def failure_stage(root, key):
    record = load_terminal(root / "build-stage" / key)
    if isinstance(record, dict) and record.get("package") == key and record.get("stage") in BUILD_STAGES:
        return record["stage"]
    return None


def build(job_path):
    job = json.loads(Path(job_path).read_text())
    validate_job(job)
    p = job["package"]
    source = p["source_sha"]
    cwd = Path.cwd()
    check(workspace.git(cwd, "rev-parse", "HEAD") == source, "workspace SHA mismatch")
    branch, dest = target(p)
    check(not any(path.is_symlink() for path in (*dest.parents, dest)), "symlinked destination")
    check(not dest.exists(), "delivery already present")
    check(not workspace.git(cwd, "ls-remote", "--heads", "origin", "refs/heads/" + branch), "branch already present")
    spec, oid, cases = inputs(cwd, p)
    with tempfile.TemporaryDirectory() as temp:
        case = Path(temp)
        prompt = (spec + f"\nImplement solution.py exporting {p['entrypoint']} exactly as specified. "
                  "Return solution.py and test_solution.py. Write unittest tests that import from solution. "
                  "Only Python standard library. No tools or delegation.")
        with build_stage(job["id"], "generate"):
            deliver.generate(prompt=prompt, destination=case)
        with build_stage(job["id"], "unittest"):
            print(deliver.sandbox(case, "-c", deliver.UNITTEST), flush=True)
        with build_stage(job["id"], "oracle"):
            evidence = oracle.verify(case, job, cases)
        evidence.update(source=source, oracle_blob=oid,
                        solution_sha256=hashlib.sha256((case / "solution.py").read_bytes()).hexdigest())
        folder = STATE / "acceptance"
        folder.mkdir(exist_ok=True)
        dispatch.publish(STATE, folder / job["id"], evidence)
        check(json.loads((folder / job["id"]).read_text()) == evidence, "conflicting acceptance evidence")
        print(json.dumps(evidence), flush=True)
        dest.mkdir(parents=True)
        for name in deliver.FILES:
            (dest / name).write_bytes((case / name).read_bytes())
    paths = sorted(str(dest / name) for name in deliver.FILES)
    workspace.git(cwd, "add", "--", *paths)
    check(workspace.git(cwd, "diff", "--cached", "--name-only").splitlines() == paths, "staged paths mismatch")
    workspace.git(cwd, "-c", "user.name=Codex", "-c", "user.email=codex@localhost", "commit",
                  "-m", f"Deliver issue #{p['issue']} at package {job['id'][:16]}")
    with build_stage(job["id"], "push"):
        workspace.git(cwd, "push", "origin", f"HEAD:refs/heads/{branch}")


def approval_url(job, root=None):
    root = STATE if root is None else root
    key = job["id"]
    path = root / "approvals" / key
    check(path.is_file(), "missing durable approval")
    approval = json.loads(path.read_text())
    cid = approval["comment_id"]
    check(type(cid) is int and cid > 0, "invalid approval id")
    issue = job["package"]["issue"]
    url = f"https://github.com/{job['package']['repo']}/issues/{issue}#issuecomment-{cid}"
    decision = json.loads((root / "decisions" / str(cid)).read_text())
    check(decision["status"] == "accepted" and decision["job"] == job and decision["issue"] == issue
          and decision["comment_id"] == cid and approval["url"] == decision["url"] == url
          and decision["login"] == "fallrising" and decision["association"] == "OWNER"
          and decision["created_at"] == decision["updated_at"] and decision["package_sha256"] == key
          and re.fullmatch("[0-9a-f]{40}", decision["launcher_sha"]), "approval binding mismatch")
    return url


def execute(job):
    validate_job(job)
    approved_by = approval_url(job)
    execution = {"package": job["id"], "launcher_sha": workspace.git(ROOT, "rev-parse", "HEAD"),
                 "started": dispatch.now(), "approval": approved_by}
    check(publish_local(STATE, "executions", job["id"], execution) == execution, "attempt already started")
    p = job["package"]
    job_dir = STATE / "jobs" / job["id"]
    branch, _ = target(p)
    verify_source(ROOT, p)
    record = workspace.run(ROOT, STATE / "workspaces", job["id"], p["source_sha"], branch,
                           [sys.executable, "-B", str(Path(__file__).resolve()), "build", str(job_dir)], timeout=600)
    check(record["status"] == "removed", "build held: see workspace receipt")
    head = record["head"]
    return publish_result(job, head)


def verify_acceptance(job, head, root=None):
    root = STATE if root is None else root
    p = job["package"]
    approved_by = approval_url(job, root)
    execution = json.loads((root / "executions" / job["id"]).read_text())
    check(execution["package"] == job["id"] and execution["approval"] == approved_by
          and re.fullmatch("[0-9a-f]{40}", execution["launcher_sha"]), "execution binding mismatch")
    path = root / "acceptance" / job["id"]
    check(path.is_file(), "missing independent acceptance evidence")
    evidence = json.loads(path.read_text())
    source = p["source_sha"]
    check(workspace.git(ROOT, "rev-list", "--parents", "-n", "1", head) == head + " " + source,
          "unexpected delivery parent")
    _, folder = target(p)
    outputs = sorted(str(folder / name) for name in deliver.FILES)
    check(workspace.git(ROOT, "diff", "--name-only", source, head).splitlines() == outputs,
          "unexpected delivery paths")
    oracle_id = blob_id(ROOT, source, p["acceptance"])
    cases = oracle.select(p, oracle_id, workspace.git(ROOT, "cat-file", "blob", oracle_id))
    solution_id = blob_id(ROOT, head, str(folder / "solution.py"))
    submitted = subprocess.check_output(["git", "cat-file", "blob", solution_id], cwd=ROOT, timeout=120)
    expected = {"package": job["id"], "source": source, "entrypoint": p["entrypoint"], "oracle_blob": oracle_id,
                "cases": len(cases), "solution_sha256": hashlib.sha256(submitted).hexdigest()}
    check(type(evidence.get("cases")) is int and evidence == expected, "acceptance binding mismatch")
    return approved_by


class DeliveryNotVisible(Exception):
    """The existing GitHub effect was absent during read-only reconciliation."""


def publish_result(job, head, *, existing_only=False, root=None):
    root = STATE if root is None else root
    validate_job(job)
    p = job["package"]
    branch, _ = target(p)
    check(isinstance(head, str) and re.fullmatch("[a-f0-9]{40}", head), "invalid delivered head")
    check(workspace.git(ROOT, "ls-remote", "--heads", "origin", "refs/heads/" + branch).split()[:1] == [head],
          "remote branch moved")
    # Older runs kept only their exact PASS tuple. Only readback is possible for them.
    legacy = not any((root / group / job["id"]).exists() for group in ("executions", "acceptance", "approvals"))
    if legacy:
        record = json.loads((root / "receipts" / job["id"]).read_text())
        check(record["job"] == job and record["result"].startswith("PASS " + head + " "), "unverified legacy result")
        attribution = ""
    else:
        workspace.git(ROOT, "fetch", "--quiet", "--no-tags", "origin", "refs/heads/" + branch)
        attribution = "\nApproval " + verify_acceptance(job, head, root)
    prs = api(p, f"pulls?state=all&base=main&head=fallrising:{branch}")
    check(len(prs) <= 1, "ambiguous delivery PRs")
    if not prs:
        if existing_only:
            raise DeliveryNotVisible("PR")
        check(not legacy, "legacy PR missing; operator inspection required")
        deliver.output("gh", "pr", "create", "-R", p["repo"], "--draft", "--base", "main", "--head", branch,
                       "--title", f"Deliver #{p['issue']} · {p['entrypoint']}",
                       "--body", f"Refs #{p['issue']}\nPackage {job['id']}\nSource {p['source_sha']}\nHead {head}{attribution}")
        prs = api(p, f"pulls?state=all&base=main&head=fallrising:{branch}")
    check(len(prs) == 1, "missing PR after readback")
    pr = prs[0]
    check(pr["head"]["sha"] == head and pr["head"]["repo"]["full_name"] == p["repo"]
          and (pr["state"] == "open" or pr.get("merged_at"))
          and {f"Package {job['id']}", f"Refs #{p['issue']}", f"Source {p['source_sha']}", f"Head {head}"}
          <= set((pr["body"] or "").splitlines()) and (legacy or attribution.strip() in pr["body"].splitlines()),
          "PR readback mismatch")
    marker = "Gatling development " + job["id"]
    body = f"{marker}\nPASS · {head}\n{pr['html_url']}{attribution}"
    url = publish_comment(p, marker, body, create=not legacy, existing_only=existing_only)
    result = f"PASS {head} {pr['html_url']} {url}"
    if legacy:
        check(record["result"] == result, "legacy PASS tuple mismatch")
    return result


def publish_comment(p, marker, body, *, create=True, existing_only=False):
    endpoint = f"repos/{p['repo']}/issues/{p['issue']}/comments"
    lines = deliver.output("gh", "api", "--paginate", endpoint, "--jq", ".[] | @json").splitlines()
    owned = [c for c in map(json.loads, lines) if c["user"]["login"] == "fallrising"]
    if existing_only:
        blocked = "Gatling development BLOCKED " + marker.removeprefix("Gatling development ")
        check(all(blocked not in c["body"].splitlines() for c in owned), "conflicting public terminal receipts")
    existing = [c for c in owned if marker in c["body"].splitlines()]
    check(len(existing) <= 1, "ambiguous delivery receipts")
    if existing_only and not existing:
        raise DeliveryNotVisible("PASS comment")
    check(existing or create, "legacy receipt missing; operator inspection required")
    item = existing[0] if existing else api(p, f"issues/{p['issue']}/comments", "-f", "body=" + body)
    check(api(p, f"issues/comments/{item['id']}")["body"] == body, "receipt readback mismatch")
    return item["html_url"]


def valid_ticket(value, key):
    try:
        validate_job(value)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return value if value["id"] == key else None


def load_terminal(path):
    try:
        return json.loads(path.read_text())
    except (ValueError, FileNotFoundError):
        return None


def admitted_ticket(root, key):
    original = valid_ticket(load_terminal(root / "jobs" / key), key)
    if original is not None:
        return original
    decision = accepted_decision(root, key)
    return decision["job"] if decision else None


def accepted_decision(root, key):
    for path in (root / "decisions").glob("*"):
        decision = load_terminal(path)
        if not isinstance(decision, dict) or decision.get("status") != "accepted":
            continue
        job = valid_ticket(decision.get("job"), key)
        if job is None:
            continue
        issue = job["package"]["issue"]
        expected_url = f"https://github.com/{AUTHORIZED_REPO}/issues/{issue}#issuecomment-{path.name}"
        if (path.name.isdecimal() and str(decision.get("comment_id")) == path.name
                and decision.get("issue") == issue and decision.get("package_sha256") == key
                and decision.get("login") == "fallrising" and decision.get("association") == "OWNER"
                and decision.get("url") == expected_url):
            return decision
    return None


def report_blocked(root, path):
    key = path.name
    if (root / "reported" / key).exists() or (root / "reconciled" / key).exists():
        return
    receipt = load_terminal(path)
    valid = isinstance(receipt, dict) and valid_ticket(receipt.get("job"), key) is not None
    reason = receipt.get("result") if valid else None
    if not isinstance(reason, str) or not reason.strip():
        job = admitted_ticket(root, key)
        check(job is not None, "terminal package has no valid admission evidence")
        reason = "BLOCKED: inspect local receipt"
    else:
        if not reason.startswith("BLOCKED"):
            return
        job = receipt["job"]
    record_path = root / "workspaces" / key / "receipt.json"
    workspace_record = load_terminal(record_path)
    state = workspace_record.get("status") if isinstance(workspace_record, dict) else "unknown"
    if not record_path.exists():
        state = "not-created"
    if state not in ("starting", "running", "cleanup_pending", "held", "removed", "not-created"):
        state = "unknown"
    if state == "removed":
        reconcile(key, root=root, existing_only=True)
        return
    marker = "Gatling development BLOCKED " + key
    approval = root / "approvals" / key
    pointer = load_terminal(approval)
    url = pointer.get("url") if isinstance(pointer, dict) else None
    if not isinstance(url, str) or not re.fullmatch(
            rf"https://github\.com/{AUTHORIZED_REPO}/issues/{job['package']['issue']}#issuecomment-[1-9][0-9]*", url):
        url = "no verified approval link"
    if not re.fullmatch(r"BLOCKED: (?:[A-Za-z]{1,64}|previous execution outcome unknown)", reason):
        reason = "BLOCKED: inspect local receipt"
    stage = failure_stage(root, key)
    if stage:
        reason = f"BLOCKED · failure_stage={stage}"
    body = publish_local(root, "blocked-outbox", key,
                         f"{marker}\n{reason} · workspace {state}\nApproval {url}")
    comment = publish_comment(job["package"], marker, body)
    publish_local(root, "reported", key, {"url": comment, "finished": dispatch.now()})


def maintenance(root=STATE):
    """Repair the admission -> enqueue gap and report terminal outcomes independently."""
    failures = 0
    for group in ("decisions", "receipts"):
        for path in (root / group).glob("*"):
            quarantine = f"{group}-{path.name}"
            if (root / "quarantine" / quarantine).exists():
                continue
            try:
                if group == "decisions":
                    decision = json.loads(path.read_text())
                    check(str(decision["comment_id"]) == path.name and decision["status"] in {"accepted", "rejected", "duplicate"},
                          "invalid decision")
                    if decision["status"] == "accepted":
                        validate_job(decision["job"])
                    restore_admission(root, decision)
                else:
                    report_blocked(root, path)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                diagnostic = {"status": "BLOCKED", "error": type(exc).__name__}
                if group == "receipts" and delivery_needs_readback(root, path.name):
                    diagnostic["stage"] = "delivery_readback"
                    if type(exc) is ValueError:
                        diagnostic["reason"] = str(exc)[:200]
                publish_local(root, "quarantine", quarantine, diagnostic)
                failures += 1
            except (OSError, subprocess.SubprocessError):
                failures += 1
    if failures:
        raise ValueError(f"{failures} development record(s) need reconciliation")


def reconcile(key, *, root=None, existing_only=False):
    root = STATE if root is None else root
    check(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "invalid package ID")
    with (root / "worker.lock").open("a") as lock:
        if existing_only:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            if (root / "reconciled" / key).exists() or (root / "reported" / key).exists():
                return
        else:
            fcntl.flock(lock, fcntl.LOCK_EX)
        job = load_terminal(root / "jobs" / key)
        check(isinstance(job, dict), "missing or invalid original job")
        validate_job(job)
        if existing_only:
            receipt = load_terminal(root / "receipts" / key)
            check(isinstance(receipt, dict) and receipt.get("job") == job, "worker receipt binding mismatch")
        check(job["id"] == key, "wrong package record")
        branch, _ = target(job["package"])
        record = json.loads((root / "workspaces" / key / "receipt.json").read_text())
        check(record["source"] == job["package"]["source_sha"]
              and record["branch"] == branch and record["attempt"] == key, "delivery record requires inspection")
        if not existing_only and record["status"] == "cleanup_pending":
            record = workspace.finish_cleanup(ROOT, root / "workspaces" / key / "receipt.json", record)
        check(record["status"] == "removed", "delivery record requires inspection")
        try:
            result = publish_result(job, record["head"], existing_only=existing_only, root=root)
        except DeliveryNotVisible:
            # A delayed list read can omit a newly created PR or comment. Retry next tick.
            return
        dispatch.publish(root, root / "receipts" / key, {"job": job, "result": result, "finished": dispatch.now()})
        # Preserve any earlier BLOCKED receipt and record the compensation separately.
        folder = root / "reconciled"
        folder.mkdir(exist_ok=True)
        dispatch.publish(root, folder / key, {"result": result, "finished": dispatch.now()})
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "digest", "preflight", "drain", "build", "reconcile"])
    parser.add_argument("file", nargs="?")
    args = parser.parse_args()
    if args.action == "digest":
        print(digest(json.loads(Path(args.file).read_text())))
    elif args.action == "preflight":
        if not args.file:
            parser.error("preflight requires a package JSON file, or - for stdin")
        try:
            contents = sys.stdin.read() if args.file == "-" else Path(args.file).read_text()
            print(json.dumps(preflight(json.loads(contents)), ensure_ascii=False))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            sys.exit(f"preflight failed: {exc}")
    elif args.action == "build":
        build(args.file)
    elif args.action == "reconcile":
        print(reconcile(args.file))
    else:
        dispatch.initialize(STATE)
        if args.action == "drain":
            dispatch.drain(STATE, execute)
