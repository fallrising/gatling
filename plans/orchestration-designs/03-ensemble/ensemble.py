"""Offline cache-policy ensemble. Run in a new directory for each experiment."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
INPUT_MARK = "ENS-INPUT-A"
IDENTITY_MARK = "ENS-IDENTITY-A"
OPTIONS = {"write": ("retain", "invalidate", "refresh"), "offline": ("error", "snapshot")}


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(path):
    def unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON field")
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)


def rules_from(spec):
    block, = re.findall(r"```json\n(.*?)\n```", spec.read_text(encoding="utf-8"), re.S)
    return json.loads(block)


@dataclass
class Proposal:
    id: str
    ctx_dir: Path
    marker: str
    anon_path: Path | None = None


def render_fixture(ctx):
    """The generator's complete input is its own directory."""
    task = read(ctx / "input.json")
    spec = ctx.joinpath("spec.md").read_text(encoding="utf-8")
    return {"source": str(ctx), "model": task["model"], "marker": task["marker"],
            "spec_sha256": hashlib.sha256(spec.encode()).hexdigest(), "proposal": task["fixture"]}


def generate(spec, n, root, *, render=render_fixture):
    if not 1 <= n <= 5:
        raise ValueError("N must be between 1 and 5")
    spec_bytes = spec.read_bytes()
    root.mkdir(mode=0o700)
    (root / "spec.md").write_bytes(spec_bytes)
    proposals = []
    for i, letter in enumerate("abcde"[:n], 1):
        ctx = root / "ctx" / f"P{i}"
        ctx.mkdir(parents=True)
        marker = INPUT_MARK if i == 1 else ""
        proposal = Proposal(ctx.name, ctx, marker)
        proposals.append(proposal)
        (ctx / "spec.md").write_bytes(spec_bytes)
        try:
            fixture = read(HERE / "fixtures" / f"{letter}.json")
        except (OSError, ValueError) as exc:
            dump(ctx / "failure.json", {"error": type(exc).__name__})
            continue
        dump(ctx / "input.json", {"model": f"fixture-{letter}", "marker": marker, "fixture": fixture})
        try:
            raw = render(ctx)
        except Exception as exc:
            # The failure belongs to this provider invocation only.
            dump(ctx / "failure.json", {"error": type(exc).__name__})
        else:
            dump(ctx / "raw.json", raw)
    return proposals


def check_isolation(proposals):
    for p in proposals:
        input_path = p.ctx_dir / "input.json"
        if input_path.exists():
            if read(input_path)["marker"] != p.marker:
                raise ValueError(f"{p.id}: wrong input marker")
        elif not (p.ctx_dir / "failure.json").is_file():
            raise ValueError(f"{p.id}: missing generator input")
        if not p.marker and any(INPUT_MARK in f.read_text(encoding="utf-8")
                                for f in p.ctx_dir.rglob("*") if f.is_file()):
            raise ValueError(f"{p.id}: isolated input leaked")


def check_body(body, rules):
    if set(body) != {"policy", "evidence", "improvement"} or set(body["policy"]) != set(OPTIONS):
        raise ValueError("unexpected proposal fields")
    for policy in (body["policy"], body["improvement"]):
        if not isinstance(policy, dict) or any(v not in OPTIONS.get(k, ()) for k, v in policy.items()):
            raise ValueError("unknown policy setting")
    evidence = body["evidence"]
    if not isinstance(evidence, list) or any(code not in rules["evidence"] for code in evidence):
        raise ValueError("unknown evidence")


def blind_inputs(directory, rules):
    files = sorted(directory.iterdir())
    if not 1 <= len(files) <= 5:
        raise ValueError("unexpected anonymous case count")
    result = {}
    for i, path in enumerate(files, 1):
        case = f"P{i}"
        if path.name != f"{case}.anon.md" or path.is_symlink() or not path.is_file():
            raise ValueError("unexpected adjudication input")
        body = read(path)
        if body != {"status": "MISSING"}:
            check_body(body, rules)
        result[case] = body
    return result


def anonymize(proposals, *, rng=None):
    check_isolation(proposals)
    root = proposals[0].ctx_dir.parents[1]
    rules = rules_from(proposals[0].ctx_dir / "spec.md")
    parent = root / "adjudication"
    parent.mkdir()
    shuffled = list(proposals)
    (rng or random.SystemRandom()).shuffle(shuffled)
    if len(shuffled) > 1 and shuffled == proposals:
        shuffled.append(shuffled.pop(0))
    mapping = []
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "input"
        stage.mkdir()
        for i, p in enumerate(shuffled, 1):
            name = f"P{i}.anon.md"
            p.anon_path = parent / "input" / name
            if (p.ctx_dir / "failure.json").is_file():
                body = {"status": "MISSING"}
            else:
                body = read(p.ctx_dir / "raw.json")["proposal"]
                check_body(body, rules)
            dump(stage / name, body)
            mapping.append({"id": p.id, "ctx_dir": str(p.ctx_dir), "anon_path": name,
                            "identity": IDENTITY_MARK if p.marker else p.id})
        blind_inputs(stage, rules)
        dump(root / "mapping.json", mapping)
        stage.rename(parent / "input")
    return parent / "input"


def simulate(policy, actions):
    origin, cached, snapshot, reads = "v1", None, None, 0
    observed = None
    for action in actions:
        if action == "write":
            origin = "v2"
            if policy["write"] == "refresh":
                cached = snapshot = origin
            elif policy["write"] == "invalidate":
                cached = None
        elif action in ("warm", "online", "repeat_cost"):
            before = reads
            if cached is None:
                reads += 1
                cached = snapshot = origin
            observed = reads - before if action == "repeat_cost" else cached
        elif action == "offline":
            observed = cached or (snapshot if policy["offline"] == "snapshot" else None) or "UNAVAILABLE"
        else:
            raise ValueError(f"unknown action {action}")
    return observed


@dataclass
class Budget:
    limit: int
    steps: int = 0

    def spend(self):
        if self.steps >= self.limit:
            raise ValueError("review step limit exceeded")
        self.steps += 1


def acceptance(policy, rules, budget):
    checks = []
    for case in rules["cases"]:
        budget.spend()
        observed = simulate(policy, case["actions"])
        expected = case["expected"]
        passed = observed in expected if isinstance(expected, list) else observed == expected
        checks.append({**case, "observed": observed, "passed": passed})
    return checks


def review(case, body, rules, reviewers, budget):
    if body == {"status": "MISSING"}:
        return dict(case=case, score=None, risks=["generation failed"], verdict="MISSING")
    checks = acceptance(body["policy"], rules, budget)
    risks = [f"{c['name']}: {c['actions']} → {c['observed']} (expected {c['expected']})"
             for c in checks if not c["passed"]]
    eligible = not risks
    votes = {}
    score = 0
    for reviewer in reviewers:
        vote = {}
        for dimension, criteria in rules["rubric"][reviewer].items():
            budget.spend()
            hits = [code for code in criteria if code in body["evidence"]]
            vote[dimension] = {"score": len(hits), "evidence": hits}
            score += len(hits)
            missing = [code for code in criteria if code not in hits]
            if missing:
                risks.append(f"{reviewer}/{dimension} lacks {', '.join(missing)}")
        votes[reviewer] = vote
    return dict(case=case, score=score, risks=risks, votes=votes, checks=checks,
                verdict="eligible" if eligible else "disqualified")


def adjudicate(anon_dir, spec, *, reviewers=("R1", "R2"), destination=None):
    if reviewers not in (("R1",), ("R1", "R2")):
        raise ValueError("unknown review arm")
    rules = rules_from(spec)
    budget = Budget(rules["step_limit"])
    bodies = blind_inputs(anon_dir, rules)
    records = [review(case, body, rules, reviewers, budget) for case, body in bodies.items()]
    ranked = sorted((r for r in records if r["verdict"] == "eligible"),
                    key=lambda r: r["score"], reverse=True)
    winner = None
    selected_policy = None
    integrations = []
    if len(ranked) < 2:
        reason = "fewer than two eligible cases"
    elif ranked[0]["score"] == ranked[1]["score"]:
        reason = "tied highest eligible score"
    else:
        winner = ranked[0]["case"]
        reason = "highest eligible score"
        selected_policy = bodies[winner]["policy"].copy()
        for r in ranked:
            donor = r["case"]
            patch = bodies[donor]["improvement"]
            if donor == winner or not patch:
                continue
            trial = selected_policy | patch
            checks = acceptance(trial, rules, budget)
            accepted = all(c["passed"] for c in checks)
            integrations.append(dict(donor=donor, patch=patch, checks=checks, accepted=accepted))
            if accepted:
                selected_policy = trial
    decision = dict(winner=winner, reason=reason, policy=selected_policy, integrations=integrations,
                    steps=budget.steps, limit=budget.limit)
    lines = ["# 快取失效策略裁決", "", f"基底：{winner or 'PENDING'} ({reason})", ""]
    for index, record in enumerate(records, 1):
        status = record["verdict"]
        if status == "eligible" and winner:
            status = "selected" if record["case"] == winner else f"lower score than {winner}"
        record["verdict"] = status
        lines += [f"## {record['case']}: {status}", f"分數：{record['score']} · review-log.jsonl L{index}",
                  "風險：" + (" / ".join(record["risks"]) or "無已知反例或證據缺項"), ""]
    lines.append(f"整合驗證（review-log.jsonl L{len(records)+1}）")
    for item in integrations:
        failed = [f"{c['name']} 讀得 {c['observed']}" for c in item["checks"] if not c["passed"]]
        outcome = "拒絕移植，" + "、".join(failed) if failed else "全部通過，採用移植"
        lines.append(f"- {item['donor']} {item['patch']}：{outcome}")
    target = destination or anon_dir.parent / "result"
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        (stage / "report.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
        with (stage / "review-log.jsonl").open("w", encoding="utf-8") as log:
            for entry in [*records, {"decision": decision}]:
                log.write(json.dumps(entry, ensure_ascii=False)+"\n")
        stage.rename(target)
    return decision


def run(root, n=3, seed=None, *, render=render_fixture):
    proposals = generate(HERE / "spec.md", n, root, render=render)
    spec = root / "spec.md"
    directory = anonymize(proposals, rng=random.Random(seed) if seed is not None else None)
    arms = {}
    for name, reviewers in [("single", ("R1",)), ("cross", ("R1", "R2"))]:
        arms[name] = adjudicate(directory, spec, reviewers=reviewers, destination=root / name)
    # Charge actual fixture invocations independently of adjudication steps.
    # Both sampling conditions share the first invocation of the identical generator.
    costs = [int((p.ctx_dir / "input.json").is_file()) for p in proposals]
    comparison = {"generation": {"one_sample_steps": costs[0], "n_sample_steps": sum(costs),
                                 "extra_steps": sum(costs[1:])},
                  "review": arms}
    # The outbox is the sole export point. One atomic local record, no retries.
    outbox = root / "outbox"
    outbox.mkdir()
    with TemporaryDirectory(dir=outbox) as tmp:
        entry = Path(tmp) / "entry"
        dump(entry, {"report": "cross/report.md", "review_log": "cross/review-log.jsonl",
                     "comparison": comparison})
        entry.rename(outbox / "report.json")
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new private run directory")
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--seed", type=int, help="repeat a fixture permutation")
    args = parser.parse_args()
    print(json.dumps(run(args.output, args.count, args.seed), ensure_ascii=False, indent=2))
