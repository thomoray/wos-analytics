"""Shared helpers for sproto fields that hold *either* a UTF-8 name *or* a raw
rid blob — the game sends the rid when the name isn't in the client's cache."""


def text_or_empty(raw) -> str:
    """A name/text field → str, '' when absent."""
    if isinstance(raw, (bytes, bytearray)):
        return raw.decode("utf-8", "replace")
    return "" if raw is None else str(raw)


def name_or_rid(raw) -> tuple[str | None, int | None]:
    """Returns (name, None) for valid UTF-8, (None, rid) for a raw id blob,
    (None, None) when absent."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return None, None
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, int.from_bytes(raw, "little")
