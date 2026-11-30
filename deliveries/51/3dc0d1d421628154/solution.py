def committed_fetch(local: list[str], hw: int, offset: int) -> dict[str, list[str] | int] | str:
    """Fetch records starting at offset up to the exclusive commit boundary."""
    if offset < 0 or offset > hw:
        return "OFFSET_OUT_OF_RANGE"

    return {"records": local[offset:hw], "next_offset": hw}
