"""Frozen independent oracle for C002; run inside the test sandbox."""
from solution import committed_fetch


def check(local, hw, offset, expected):
    original = local.copy()
    result = committed_fetch(local, hw, offset)
    if result != expected or local != original:
        raise AssertionError((original, hw, offset, expected, result, local))


if __name__ == "__main__":
    count = 0
    for local in ([], ["a"], ["a", "b", "c"], ["a", "b", "changed"], ["x", "x", ""]):
        for hw in range(len(local) + 1):
            for offset in range(-1, len(local) + 2):
                expected = "OFFSET_OUT_OF_RANGE"
                if 0 <= offset <= hw:
                    expected = {"records": [v for i, v in enumerate(local) if offset <= i < hw],
                                "next_offset": hw}
                check(local, hw, offset, expected)
                count += 1
    print(f"{count} C002 boundary and non-mutation checks passed")
