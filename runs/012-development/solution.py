def committed_fetch(local, hw, offset):
    """Return the committed records starting at offset and the next offset."""
    if offset < 0 or offset > hw:
        return "OFFSET_OUT_OF_RANGE"
    return {"records": local[offset:hw], "next_offset": hw}
