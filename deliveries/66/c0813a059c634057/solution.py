def committed_fetch(local: list[str], hw: int, offset: int) -> dict[str, list[str] | int] | str:
    """Return committed records starting at offset, or an out-of-range error."""
    if offset < 0 or offset > hw:
        return "OFFSET_OUT_OF_RANGE"

    return {"records": local[offset:hw], "next_offset": hw}
