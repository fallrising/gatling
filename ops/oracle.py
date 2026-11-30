"""Independent, host-side acceptance for isolated pure JSON function calls."""
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import tempfile
import time

C002_BLOB = "64dd9018eb538c98e2810b2422260e3d7befc40f"
MAX_CASES = 256
MAX_BYTES = 128 * 1024

# The only code that imports a submission runs in a fresh sandbox for one call.
# The parent alone knows the expected result and decides whether it matches.
ADAPTER = """
import json, resource, sys
# Apply the process cap after bubblewrap has created its namespace.
resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))
args = json.load(sys.stdin)
sys.path.insert(0, "/case")
import solution
result = getattr(solution, sys.argv[1])(*args)
print(json.dumps({"value": result, "after": args}, allow_nan=False))
"""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def c002_cases():
    cases = []
    for local in ([], ["a"], ["a", "b", "c"], ["a", "b", "changed"], ["x", "x", ""]):
        for hw in range(len(local) + 1):
            for offset in range(-1, len(local) + 2):
                expected = "OFFSET_OUT_OF_RANGE"
                if 0 <= offset <= hw:
                    expected = {"records": local[offset:hw], "next_offset": hw}
                cases.append({"args": [local, hw, offset], "expected": expected})
    require(len(cases) == 83, "C002 case count changed")
    return cases


def select(package, blob, text):
    if package["acceptance"].endswith(".py"):
        require((package["entrypoint"], package["acceptance"], blob) ==
                ("committed_fetch", "runs/012-development/acceptance.py", C002_BLOB),
                "unsupported legacy acceptance profile")
        return c002_cases()
    require(package["acceptance"].endswith(".json") and len(text.encode()) <= MAX_BYTES,
            "unsupported acceptance profile")
    profile = json.loads(text)
    require(isinstance(profile, dict) and set(profile) == {"version", "entrypoint", "cases"}
            and type(profile["version"]) is int and profile["version"] == 1
            and profile["entrypoint"] == package["entrypoint"], "invalid acceptance profile identity")
    cases = profile["cases"]
    require(isinstance(cases, list) and 0 < len(cases) <= MAX_CASES, "invalid acceptance case count")
    for case in cases:
        require(isinstance(case, dict) and set(case) == {"args", "expected"}
                and isinstance(case["args"], list) and len(case["args"]) <= 32, "invalid acceptance case")
        require(len(canonical(case)) <= MAX_BYTES // 2, "acceptance case too large")
    return cases


def limits():
    # stdout goes to a real temporary file so the kernel enforces the bound
    # even if a submission prints continuously.
    for name, cap in [(resource.RLIMIT_FSIZE, MAX_BYTES), (resource.RLIMIT_CPU, 2),
                      (resource.RLIMIT_AS, 192 * 1024 * 1024)]:
        _, hard = resource.getrlimit(name)
        value = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(name, (value, value))


def observe(folder, entrypoint, args, timeout):
    cmd = ["bwrap", "--die-with-parent", "--unshare-all", "--new-session", "--clearenv",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
           "--dev", "/dev", "--dir", "/case", "--ro-bind", str(Path(folder) / "solution.py"),
           "/case/solution.py", "--chdir", "/case", "/usr/bin/python3", "-I", "-S", "-B", "-c", ADAPTER,
           entrypoint]
    with tempfile.TemporaryFile() as output:
        subprocess.run(cmd, input=canonical(args).encode(), stdout=output, stderr=subprocess.DEVNULL,
                       check=True, timeout=timeout, preexec_fn=limits)
        output.seek(0)
        result = output.read(MAX_BYTES + 1)
    require(0 < len(result) < MAX_BYTES, "missing or excessive oracle reply")
    return json.loads(result)


def verify(folder, job, cases, observer=observe):
    digest = hashlib.sha256(canonical(job["package"]).encode()).hexdigest()
    require(digest == job["id"], "oracle package ID mismatch")
    require(0 < len(cases) <= MAX_CASES, "missing or excessive oracle cases")
    deadline = time.monotonic() + 45
    passed = 0
    for index, case in enumerate(cases):
        remaining = deadline - time.monotonic()
        require(remaining > 0, "oracle deadline exceeded")
        answer = observer(folder, job["package"]["entrypoint"], case["args"], min(3, remaining))
        require(canonical(answer) == canonical({"value": case["expected"], "after": case["args"]}),
                f"oracle case {index + 1} result or arguments differ")
        passed += 1
    return {"package": digest, "entrypoint": job["package"]["entrypoint"], "cases": passed}
