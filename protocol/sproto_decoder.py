"""
Sproto binary decoder — exact implementation based on cloudwu/sproto spec.

Verified against production PCAP captures from panda.pcap; four independently-
checkable fields (power, state, player_id, level) matched in-game screenshots
exactly. Functions are ported from the PCAP-Viewer research scripts
(analyze_pcap.py and extract_observed.py).
"""


def unpack_sproto(data: bytes) -> bytes:
    """
    Unpack sproto's run-length zero compression.

    Each byte is a header mask:
      0xFF → raw block: next byte is (count - 1), followed by count * 8 raw bytes
      else → 8 bits, each selecting whether the corresponding output byte
             comes from the input stream (bit=1) or is a zero (bit=0)
    """
    output = bytearray()
    offset = 0
    while offset < len(data):
        header = data[offset]
        offset += 1
        if header == 0xFF:
            if offset >= len(data):
                raise ValueError("unpack_sproto: missing raw-block count")
            size = (data[offset] + 1) * 8
            offset += 1
            if offset + size > len(data):
                raise ValueError("unpack_sproto: short raw block")
            output.extend(data[offset: offset + size])
            offset += size
            continue
        for bit in range(8):
            if header & (1 << bit):
                if offset >= len(data):
                    raise ValueError("unpack_sproto: short packed block")
                output.append(data[offset])
                offset += 1
            else:
                output.append(0)
    return bytes(output)


def fields(raw: bytes) -> dict:
    """
    Decode one sproto block into {tag: value}.

    Layout after unpack_sproto():
      count (u16 LE) | headers[0..count-1] (u16 LE each) | data area

    For each header:
      odd  → skip (header + 1) // 2 tags (no value)
      0    → blob: read 4-byte LE length from data area, consume that many bytes
      even → inline int: (header - 2) // 2
    """
    count = int.from_bytes(raw[:2], "little")
    headers = [int.from_bytes(raw[2 + 2 * i: 4 + 2 * i], "little") for i in range(count)]
    offset = 2 + 2 * count
    tag = 0
    result = {}
    for header in headers:
        if header & 1:
            tag += (header + 1) // 2
            continue
        if header:
            result[tag] = (header - 2) // 2
        else:
            size = int.from_bytes(raw[offset: offset + 4], "little")
            result[tag] = raw[offset + 4: offset + 4 + size]
            offset += 4 + size
        tag += 1
    return result


def records(raw: bytes):
    """
    Split a length-prefixed blob into individual sproto field dicts.

    Each record is: 4-byte LE length | that-many bytes (a sproto block).
    Stops on a zero-length record or truncated data.
    """
    offset = 0
    while offset + 4 <= len(raw):
        size = int.from_bytes(raw[offset: offset + 4], "little")
        item = raw[offset + 4: offset + 4 + size]
        if not size or len(item) != size:
            break
        yield fields(item)
        offset += 4 + size


_MISSING = object()


def number(value, default=_MISSING):
    """Convert an int-or-bytes sproto field value to a Python int (LE).

    With `default=`, a missing / empty / non-numeric value returns the default
    instead of raising.
    """
    if isinstance(value, int):
        return value
    if isinstance(value, (bytes, bytearray)) and value:
        return int.from_bytes(value, "little")
    if default is _MISSING:
        return int.from_bytes(value, "little")   # preserve original raise-on-bad
    return default


def text(value) -> str:
    """Decode a sproto bytes field to a UTF-8 string."""
    if isinstance(value, int):
        return str(value)
    return value.decode("utf-8", "replace")
