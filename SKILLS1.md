# Decoding sproto from Whiteout Survival PCAPs

This lesson explains the exact `30101` decoding path used by this workspace. Use it only with captures from accounts and devices you are authorized to inspect.

## 1. First correction: this is decoding, not decryption

The observed TCP `30101` traffic is not protected by an application-layer cipher. There is no AES key, RSA key, password, or decryption function in our decoder.

What looks unreadable is caused by four layers:

```text
TCP segmentation
  -> 2-byte packet framing
  -> sproto zero packing
  -> sproto object serialization
```

The correct words are:

- **TCP reassembly**: put TCP segments back in sequence order.
- **frame extraction**: use the two-byte length to split messages.
- **sproto unpacking**: restore zero bytes removed by the pack algorithm.
- **sproto decoding**: parse fields, arrays, nested objects, and integers.

If a future game version adds TLS or another cipher, this parser will stop producing sensible frames. Unpacking is not a way around encryption.

## 2. Complete decoding pipeline

```text
capture.pcap
   |
   | read PCAP records
   v
IPv4/TCP packets where source or destination port is 30101
   |
   | group by connection and direction
   | order by TCP sequence number
   | remove retransmitted overlap
   v
continuous client stream + continuous server stream
   |
   | read 2-byte big-endian frame length
   v
one packed sproto frame
   |
   | expand 8-byte zero-packed blocks
   v
serialized sproto bytes
   |
   | decode field headers and variable data area
   v
RPC envelope: protocol/session/body
   |
   | apply the schema learned for that protocol
   v
names, IDs, power, ranks, alliance data, coordinates, etc.
```

Every layer matters. Searching individual packets without TCP reassembly can split one logical value across two packets and produce a false failure.

## 3. Layer 1: TCP reassembly

TCP is a byte stream, not a message protocol. One game frame may be divided across several packets, or multiple frames may arrive in one packet.

The project records each payload with:

```python
{
    "direction": "C" or "S",
    "sequence": tcp_sequence_number,
    "payload": tcp_payload,
}
```

Then it:

1. separates client-to-server (`C`) from server-to-client (`S`);
2. sorts each direction by TCP sequence number;
3. removes retransmitted overlap;
4. reports missing ranges as gaps;
5. concatenates the remaining bytes.

The implementation is `stream()` in `work/analyze_pcap.py`.

Simplified version:

```python
def stream(segments):
    segments = sorted(segments, key=lambda row: row["sequence"])
    base = segments[0]["sequence"]
    output = bytearray()

    for row in segments:
        start = row["sequence"] - base
        if start > len(output):
            raise ValueError("TCP capture has a gap")
        overlap = max(0, len(output) - start)
        output.extend(row["payload"][overlap:])

    return bytes(output)
```

Why subtract `base`? TCP sequence numbers do not normally begin at zero. The first captured payload becomes stream offset zero.

Why remove `overlap`? TCP retransmission may repeat bytes already stored. Appending all retransmissions would corrupt the game stream.

## 4. Layer 2: split the TCP stream into frames

Each observed game frame has:

```text
[2-byte packed payload length, big-endian]
[that many packed bytes]
```

Example:

```text
00 10  7d 02 0c 08 b2 0f 02 14 04 05 1f 04 a1 31 ad 03
^^^^^  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
length                  16 packed bytes
```

`00 10` is big-endian hexadecimal `0x0010`, which is decimal `16`. The two length bytes are not passed to the sproto unpacker.

Minimal splitter:

```python
def frames(stream):
    offset = 0
    while offset + 2 <= len(stream):
        size = int.from_bytes(stream[offset:offset + 2], "big")
        end = offset + 2 + size
        if size == 0 or end > len(stream):
            raise ValueError("incomplete frame")
        yield stream[offset + 2:end]
        offset = end
```

Important endian rule:

```text
outer frame length: big-endian
most observed sproto numeric data: little-endian
```

Mixing those is a common reason for impossible packet sizes.

## 5. Layer 3: understand sproto zero packing

Sproto serialization often contains many zero bytes. Its pack stage represents each logical group of eight output bytes with a one-byte bit mask.

### Normal packed block

```text
[1-byte mask][only the nonzero bytes]
```

For bit position `i` from `0` through `7`:

- bit `i = 1`: consume one packed byte and place it at output position `i`;
- bit `i = 0`: output zero at position `i` without consuming a byte.

### Raw block

If the first byte is `ff`:

```text
ff [raw-block-count-minus-one] [raw bytes]
```

The raw byte count is:

```python
(count_byte + 1) * 8
```

For one fully nonzero eight-byte block:

```text
ff 00 01 02 03 04 05 06 07 08
```

This expands to:

```text
01 02 03 04 05 06 07 08
```

### Exact unpacking code

This is the essential algorithm used by `work/analyze_pcap.py`:

```python
def unpack_sproto(data):
    output = bytearray()
    offset = 0

    while offset < len(data):
        mask = data[offset]
        offset += 1

        if mask == 0xFF:
            count = data[offset]
            offset += 1
            size = (count + 1) * 8
            output.extend(data[offset:offset + size])
            offset += size
            continue

        for bit in range(8):
            if mask & (1 << bit):
                output.append(data[offset])
                offset += 1
            else:
                output.append(0)

    return bytes(output)
```

Production code also checks for a truncated mask, count, or raw block before reading.

## 6. Worked unpacking example, byte by byte

Packed input from the parser self-test:

```text
7d 02 0c 08 b2 0f 02  14 04 05  1f 04 a1 31 ad 03
```

### Block 1

Mask:

```text
7d hex = 01111101 binary
```

Read mask bits from least-significant bit to most-significant bit:

| Output position | Mask bit | Action/value |
|---:|---:|---|
| 0 | 1 | consume `02` |
| 1 | 0 | output `00` |
| 2 | 1 | consume `0c` |
| 3 | 1 | consume `08` |
| 4 | 1 | consume `b2` |
| 5 | 1 | consume `0f` |
| 6 | 1 | consume `02` |
| 7 | 0 | output `00` |

Expanded block:

```text
02 00 0c 08 b2 0f 02 00
```

### Block 2

```text
14 hex = 00010100 binary
```

Only bits 2 and 4 are set, so consume `04` and `05`:

```text
00 00 04 00 05 00 00 00
```

### Block 3

```text
1f hex = 00011111 binary
```

Bits 0 through 4 are set, so consume five bytes:

```text
04 a1 31 ad 03 00 00 00
```

### Final unpacked result

```text
02 00 0c 08 b2 0f 02 00
00 00 04 00 05 00 00 00
04 a1 31 ad 03 00 00 00
```

The output is always produced in logical eight-byte blocks. Padding zeros at the end may exist only to complete the final block.

## 7. Packing in the opposite direction

Understanding packing helps verify unpacking.

For every eight-byte raw block:

1. begin with mask `0`;
2. set bit `i` when raw byte `i` is nonzero;
3. write the mask;
4. write only nonzero bytes in original order;
5. if every bit is set, a raw block may be written as `ff 00 + eight bytes`.

Minimal project implementation:

```python
def pack_sproto(raw):
    assert len(raw) % 8 == 0
    packed = bytearray()

    for offset in range(0, len(raw), 8):
        block = raw[offset:offset + 8]
        mask = sum(1 << i for i, value in enumerate(block) if value)

        if mask == 0xFF:
            packed.extend(b"\xff\x00" + block)
        else:
            packed.append(mask)
            packed.extend(value for value in block if value)

    return bytes(packed)
```

This intentionally writes one raw block at a time. The decoder accepts longer raw runs, but joining them is an optimization, not necessary for correctness.

## 8. Layer 4: sproto object serialization

After unpacking, an object is divided into:

```text
[field-header count: u16 little-endian]
[that many field headers: each u16 little-endian]
[variable data area]
```

Each field header has one of three meanings.

### A. Even nonzero header: direct small integer

```python
value = (header - 2) // 2
```

Reverse encoding:

```python
header = (value + 1) * 2
```

Examples:

| Header bytes | Header number | Decoded direct value |
|---|---:|---:|
| `02 00` | 2 | 0 |
| `04 00` | 4 | 1 |
| `10 00` | 16 | 7 |
| `d6 0c` | 3286 | 1642 |

### B. Zero header: value is in the variable data area

For every zero header, consume:

```text
[value length: u32 little-endian]
[value bytes]
```

The value bytes might be:

- UTF-8 text;
- a large integer in little-endian bytes;
- a nested sproto object;
- an array of length-prefixed objects;
- an integer array;
- opaque binary data.

The bytes do not identify their semantic type. The protocol schema or repeated capture comparison tells you what they mean.

### C. Odd header: skip absent field tags

An odd header advances the current field tag by:

```python
(header + 1) // 2
```

It stores no value. This lets sproto omit unused fields without writing one header for every missing tag.

## 9. Exact field decoder

The workspace implementation is in `work/extract_observed.py`:

```python
def fields(raw):
    count = int.from_bytes(raw[:2], "little")
    headers = [
        int.from_bytes(raw[2 + 2*i:4 + 2*i], "little")
        for i in range(count)
    ]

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
            size = int.from_bytes(raw[offset:offset + 4], "little")
            result[tag] = raw[offset + 4:offset + 4 + size]
            offset += 4 + size

        tag += 1

    return result
```

The output keys are numeric field tags because no official field names are present on the wire.

## 10. Worked object example

Suppose we want an object with:

```text
field 0 = direct integer 7
field 1 = bytes "Hi"
```

Serialized bytes:

```text
02 00              header count = 2
10 00              field 0 direct header: (7 + 1) * 2 = 16
00 00              field 1 is stored in variable area
02 00 00 00        variable value length = 2
48 69              ASCII "Hi"
```

Complete object:

```text
02 00 10 00 00 00 02 00 00 00 48 69
```

The Python decoder returns:

```python
{0: 7, 1: b"Hi"}
```

Pad this object to 16 bytes before applying the pack stage:

```text
02 00 10 00 00 00 02 00 00 00 48 69 00 00 00 00
```

Packed result:

```text
45 02 10 02 0c 48 69
```

Why?

- first eight bytes use mask `45`, with nonzero positions 0, 2, and 6;
- second eight bytes use mask `0c`, with nonzero positions 2 and 3.

This is a complete pack/unpack/object-decode round trip.

## 11. Arrays used by this game

### Array of sproto objects

Observed roster/profile response arrays use:

```text
[object length: u32 little-endian][object bytes]
[object length: u32 little-endian][object bytes]
...
```

Decoder:

```python
def records(raw):
    offset = 0
    while offset + 4 <= len(raw):
        size = int.from_bytes(raw[offset:offset + 4], "little")
        item = raw[offset + 4:offset + 4 + size]
        if size == 0 or len(item) != size:
            break
        yield fields(item)
        offset += 4 + size
```

For the earlier 12-byte example object, one-element record bytes are:

```text
0c 00 00 00 02 00 10 00 00 00 02 00 00 00 48 69
^^^^^^^^^^^ ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
length 12                  object
```

### Integer arrays

Observed integer arrays begin with a width byte:

```text
04 [u32 little-endian values...]
08 [u64 little-endian values...]
```

Decoder:

```python
def int_array(raw):
    width = raw[0]
    assert width in (4, 8)
    return [
        int.from_bytes(raw[i:i + width], "little")
        for i in range(1, len(raw), width)
    ]
```

Example:

```text
04 2a 00 00 00 64 00 00 00
```

decodes as two 32-bit values:

```python
[42, 100]
```

## 12. Decode the RPC protocol and session

An unpacked client request normally begins with a two-field sproto envelope:

```text
02 00 [protocol direct header] [session direct header] [request body]
```

Real captured prefix:

```text
02 00 28 28 9e 1a
```

### Protocol

Bytes `28 28` are little-endian:

```text
0x2828 = 10280
10280 / 2 - 1 = 5139
```

### Session

Bytes `9e 1a` are little-endian:

```text
0x1a9e = 6814
6814 / 2 - 1 = 3406
```

So:

```python
fields(bytes.fromhex("02 00 28 28 9e 1a"))
```

returns:

```python
{0: 5139, 1: 3406}
```

The session is how a server response is matched to the client request. It is not an account session token.

## 13. Decode a real alliance-summary request

Unpacked request from the observed capture:

```text
02 00 28 28 9e 1a
01 00 00 00 05 00 00 00 04 cf ee de 61
00 00 00 00 00
```

Breakdown:

```text
02 00              RPC envelope has 2 headers
28 28              protocol 5139
9e 1a              session 3406

01 00              body has 1 header
00 00              body field 0 is in variable area
05 00 00 00        payload length = 5
04                  integer-array width = 4
cf ee de 61        one u32 little-endian alliance ID
00 00 00 00 00     final sproto block padding
```

Alliance ID calculation:

```python
int.from_bytes(bytes.fromhex("cf ee de 61"), "little")
# 1642000079
```

This demonstrates why a tag/name search was not present in that request. The client sent only the numeric alliance ID.

## 14. Decode a state plus alliance-ID body

Protocols `5123` and `5138` use the body created by:

```python
def roster_body(state, alliance_id):
    return (
        struct.pack("<HHHI", 2, 0, (state + 1) * 2, 4)
        + struct.pack("<I", alliance_id)
    )
```

For state `1642` and alliance ID `1642000079`:

```text
02 00              two headers
00 00              field 0 is variable bytes
d6 0c              field 1 direct value 1642
04 00 00 00        field 0 length is 4 bytes
cf ee de 61        field 0 alliance ID, little-endian
```

Notice that variable values are written after **all** headers, not immediately after their zero header.

## 15. Server responses and pushes

### Response envelope

An observed response begins:

```text
02 00 01 00 [encoded matching session]
```

`01 00` is an odd skip header. It indicates the request-only protocol field is absent. The next header contains the matching session.

The project matches a response with:

```python
if frame[:4] == b"\x02\x00\x01\x00" and frame[4:6] == expected_session:
    body = fields(frame[6:])
```

### Server push envelope

A push begins:

```text
01 00 [encoded push protocol]
```

There is no matching request session. Decode the protocol with:

```python
protocol = int.from_bytes(frame[2:4], "little") // 2 - 1
```

The project currently recognizes push protocols including map data `5652` and march updates `5658`, `5753`, and `7052`.

## 16. Decode common game objects

The wire contains numeric tags, not names. These mappings were established by comparing multiple captures with visible game values.

### Player profile

`profile()` in `work/extract_observed.py` maps:

| Tag | Interpretation | Decode |
|---:|---|---|
| `0` | nickname | UTF-8 text |
| `2` | internal player ID (`rid`) | little-endian integer |
| `3` | optional last-active timestamp | integer |
| `4` | exact power | little-endian integer |
| `5` | nested alliance object | call `fields()` again |
| `7` | optional VIP | integer |
| `8` | optional language | UTF-8 text |
| `9` | state/kingdom | integer |
| `10` | public player ID | integer |
| `11` | optional level | integer |
| `12` | optional avatar path | UTF-8 text |

Nested alliance object at tag `5`:

| Nested tag | Interpretation |
|---:|---|
| `0` | alliance ID |
| `1` | alliance tag |
| `2` | alliance name |

### Exact power example

Captured little-endian bytes:

```text
9d db 6b 2d
```

Reverse them mentally only for hexadecimal display:

```text
0x2d6bdb9d = 762043293
```

Python does it directly:

```python
power = int.from_bytes(bytes.fromhex("9d db 6b 2d"), "little")
assert power == 762_043_293
```

This is sometimes called `LE4`: a four-byte little-endian integer. It is serialization, not encryption.

### Alliance roster record from protocol 5123

| Tag | Interpretation |
|---:|---|
| `0` | internal player ID |
| `1` | R1-R5 rank |

### Full alliance details from protocol 5138

| Tag | Interpretation |
|---:|---|
| `0` | alliance ID |
| `1` | full name |
| `2` | abbreviation/tag |
| `8` | member count |
| `9` | announcement |
| `10` | description |
| `13` | leader internal ID |
| `15` | leader name |
| `16` | exact total power |
| `20` | member capacity |

The safest validation is:

```python
sum(member["power"] for member in complete_roster) == alliance["exact_power"]
```

Only perform this check when every `5123` roster ID has a matching `1023/1029` profile.

## 17. Schema discovery: how names were learned

Sproto bytes do not say `power`, `vip`, or `announcement`. We learned field meaning by controlled comparisons.

Example method for finding power:

1. capture a profile with power visible in the game;
2. decode all numeric profile fields;
3. find the value matching the UI;
4. repeat with a different player and different power;
5. confirm the same tag changes to the second value;
6. for a full roster, sum that field and compare it to alliance total power.

Evidence levels:

```text
Confirmed: matched multiple UI values and cross-checked with a total.
Inferred: values and request timing strongly suggest a meaning.
Unknown: field is preserved by numeric tag only.
```

Never rename a field solely because its number looks reasonable.

## 18. Use the included analyzer

Inspect client requests:

```powershell
python .\work\analyze_pcap.py .\capture.pcap --direction C --unpack
```

Inspect server responses/pushes:

```powershell
python .\work\analyze_pcap.py .\capture.pcap --direction S --unpack
```

Show every unpacked byte:

```powershell
python .\work\analyze_pcap.py .\capture.pcap --direction S --unpack --hex
```

Example output format:

```text
S001 packet=42 time=... offset=0 len=... head=02000100... strings=[...]
```

Meaning:

- `S001`: first server frame in the reconstructed stream;
- `packet`: PCAP packet containing the first byte of that frame;
- `offset`: byte offset inside the reconstructed stream;
- `len`: packed frame length before unpacking;
- `head`: first unpacked bytes;
- `strings`: printable ASCII sequences found after unpacking.

Decode alliance data to JSON:

```powershell
python .\work\extract_alliance_data.py .\capture.pcap -o .\decoded.json
```

Run all known parser checks:

```powershell
python .\outputs\wos_live_roster.py
```

Expected:

```text
self-test passed
```

## 19. Small standalone learning decoder

This example decodes a packed hex string without reading a PCAP:

```python
def unpack_sproto(data):
    out = bytearray()
    p = 0
    while p < len(data):
        mask = data[p]
        p += 1
        if mask == 0xFF:
            size = (data[p] + 1) * 8
            p += 1
            if p + size > len(data):
                raise ValueError("truncated raw block")
            out.extend(data[p:p + size])
            p += size
        else:
            for bit in range(8):
                if mask & (1 << bit):
                    if p >= len(data):
                        raise ValueError("truncated packed block")
                    out.append(data[p])
                    p += 1
                else:
                    out.append(0)
    return bytes(out)


packed = bytes.fromhex("7d020c08b20f021404051f04a131ad03")
raw = unpack_sproto(packed)

assert raw.hex() == "02000c08b20f0200000004000500000004a131ad03000000"
print(raw.hex(" "))
```

Save it as `learn_unpack.py`, then run:

```powershell
python .\learn_unpack.py
```

Next exercise: replace the input with one packed frame exported from a private capture, excluding the outer two-byte length.

## 20. Common decoding mistakes

### Treating each TCP packet as one game frame

Wrong because TCP segmentation is independent of application frames. Reassemble first.

### Passing the two-byte frame length into `unpack_sproto()`

Wrong because the length belongs to the outer game framing. Remove it first.

### Reading the outer length as little-endian

Wrong for the observed game frames. The outer two bytes are big-endian.

### Reading direct headers as ordinary integers

Wrong because direct values use:

```python
(header - 2) // 2
```

### Assuming every byte field is text

Wrong because a variable field may be nested sproto, an array, an integer, or opaque bytes.

### Assuming every four-byte sequence is a power value

Wrong because field boundaries and schema tags matter. Decode the containing object first.

### Forgetting padding

The pack layer works in eight-byte output blocks. Final zeros may be padding and not meaningful application fields.

### Ignoring missing TCP segments

A single missing byte changes all later masks and boundaries. Recapture instead of guessing.

### Confusing FPNN with sproto

Port `13321` uses FPNN/MessagePack. Do not run the `30101` sproto unpacker on it.

## 21. Recommended learning order

1. Manually expand the `7d` mask example.
2. Run the standalone unpack example.
3. Decode the `{0: 7, 1: b"Hi"}` object by hand.
4. Decode protocol `5139` and session `3406` from the real prefix.
5. Decode the state/alliance request body.
6. Run `analyze_pcap.py` on a short one-action capture.
7. Match one client session to its server response.
8. Decode one `5123` roster record.
9. Decode one `1023/1029` player profile.
10. Validate a power value against the game UI.

## 22. Source files for deeper study

| File/function | What to learn |
|---|---|
| `work/analyze_pcap.py::packets` | PCAP, IPv4, TCP, port filtering |
| `work/analyze_pcap.py::stream` | TCP ordering, overlap, gaps |
| `work/analyze_pcap.py::frames` | two-byte game framing |
| `work/analyze_pcap.py::unpack_sproto` | zero-pack expansion |
| `work/extract_observed.py::fields` | object header decoding |
| `work/extract_observed.py::records` | object arrays |
| `work/extract_observed.py::profile` | confirmed player schema |
| `outputs/wos_live_roster.py::request` | building RPC envelopes |
| `outputs/wos_live_roster.py::WosSession` | live framing and session matching |
| `outputs/wos_live_roster.py::self_test` | verified byte-level examples |

The shortest useful path is `unpack_sproto()` -> `fields()` -> `records()` -> one protocol-specific schema. Everything else supports those four steps.
