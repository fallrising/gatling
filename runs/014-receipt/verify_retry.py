"""Run a live recovery with a read-only gh observer and check its original receipt."""
import contextlib
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "013-recovery"))
import recovery


def main(issue):
    endpoint = f"issues/{issue}/comments"
    before = recovery.pages(endpoint)
    recovery.require(len(before) == 1, "expected one comment before recovery")
    original = before[0]
    gh = recovery.gh

    def read_only(*args):
        # Allow precisely the GET calls used by this version of recover.
        if args[:2] == ("api", "--paginate") and args[3:] == ("--jq", ".[] | @json"):
            return gh(*args)
        if args in [("api", "user", "--jq", ".login"),
                    ("api", f"repos/{recovery.REPO}/issues/{issue}")]:
            return gh(*args)
        raise AssertionError(f"unexpected gh operation: {args[:2]}")

    output = io.StringIO()
    with patch.object(recovery, "gh", read_only), patch.object(sys, "argv", ["recovery", "recover", str(issue)]):
        with contextlib.redirect_stdout(output):
            recovery.main()
    recovery.require(output.getvalue().strip() == "existing " + original["html_url"], "wrong receipt")
    recovery.require([row["id"] for row in recovery.pages(endpoint)] == [original["id"]], "comments changed")
    print(json.dumps({"comment_id": original["id"], "create_requests": 0}))


if __name__ == "__main__":
    main(int(sys.argv[1]))
