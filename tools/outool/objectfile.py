"""Offline model of the legacy Ouflex text object file (`Object<ID>`).

Parser model for legacy Ouflex text object files.

* Parses object headers, rows, duplicate properties, and malformed or unterminated values.
* This offline utility does not access a device or write controller data.

No device access.  Nothing here sends data.
"""
import re

HEADER = re.compile(rb"!(\d+)~(.):(-?\d+);")
ROW = re.compile(rb"\{(\d+);")
MAX_TEXT = 0x3FB  # writer refuses longer text values (error 6)


class Entry:
    """One header occurrence: property, kind letter, declared count and its rows."""

    def __init__(self, prop, kind, count, rows=None):
        self.prop, self.kind, self.count = prop, kind, count
        self.rows = rows if rows is not None else {}

    def __repr__(self):
        return f"Entry({self.prop}, {self.kind!r}, {self.count}, {self.rows!r})"


def lines(data):
    """Split on LF and drop one optional CR.  Reports the line ending style."""
    parts = data.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    crlf = [p.endswith(b"\r") for p in parts]
    style = "crlf" if all(crlf) else "lf" if not any(crlf) else "mixed"
    return [p[:-1] if p.endswith(b"\r") else p for p in parts], style


def load(data):
    """Simulate the controller loader.  Returns (entries, values, findings).

    `values` maps property -> {row: [bytes, ...]}, last occurrence winning, which models last occurrence wins.  `findings` lists anomalies.
    """
    entries, findings = [], []
    current = row = None
    text, style = lines(data)
    if style != "crlf":
        findings.append(dict(kind="line-endings", style=style))
    orphan = False
    for n, line in enumerate(text, 1):
        header, index = HEADER.fullmatch(line), ROW.fullmatch(line)
        if header:
            current = Entry(int(header[1]), header[2].decode(), int(header[3]))
            entries.append(current)
            row, orphan = None, False
        elif index and current is not None:
            row = int(index[1])
            orphan = row in current.rows
            if orphan:
                # A repeated row index can indicate a malformed or swallowed header.
                findings.append(dict(kind="orphan-row", line=n, property=current.prop))
            else:
                current.rows[row] = []
        elif line.startswith(b"#") and line.endswith(b";") and current is not None and row is not None:
            if orphan:
                continue
            swallowed = [int(m[1]) for m in HEADER.finditer(line[1:])]
            if swallowed:
                findings.append(dict(kind="swallowed-header", line=n, property=current.prop,
                                     swallowed=swallowed))
            current.rows[row].append(line[1:-1])
        else:
            findings.append(dict(kind="unparsed-line", line=n))
    values = {}
    for e in entries:
        values.setdefault(e.prop, {}).update(e.rows)
    return entries, values, findings


def write_text_line(value, length=None):
    """Byte-exact model of OFH_Helper_WriteTextToFile for one row."""
    length = len(value) if length is None else length
    if length > MAX_TEXT:
        raise ValueError("text longer than controller writer limit")
    buf = b"#" + (value[:length].ljust(length, b"\0") if length and value is not None else b"")
    buf += b";\n\0"
    return buf[:buf.index(b"\0")]  # fputs stops at the first NUL


def save(layout, stored):
    """Serialize like the controller.  `layout` is the entry order of the object type and
    `stored` maps property -> {row: [value, ...]} where a text value is (bytes, length16) and
    any other value is already formatted bytes (e.g. b'-50.0000').  Headers and rows use LF as the writer does."""
    out = bytearray()
    for e in layout:
        out += b"!%d~%s:%d;\n" % (e.prop, e.kind.encode(), e.count)
        for r in sorted(e.rows):
            out += b"{%d;\n" % r
            for value in stored[e.prop][r]:
                if isinstance(value, tuple):
                    out += write_text_line(*value)
                else:
                    out += b"#" + value + b";\n"
    return bytes(out)


def layout_of(reference):
    """Entry order and row sets from a structurally intact reference file."""
    entries, _, findings = load(reference)
    bad = [f for f in findings if f["kind"] != "line-endings"]
    if bad:
        raise ValueError(f"reference is not intact: {bad}")
    return entries


def stored_from(entries):
    """In-memory form of intact entries: kind I rows are text with their exact length."""
    stored = {}
    for e in entries:
        for r, vals in e.rows.items():
            stored.setdefault(e.prop, {})[r] = [(v, len(v)) if e.kind == "I" else v for v in vals]
    return stored


def diagnose(data):
    """Human-oriented integrity report for one object file."""
    entries, values, findings = load(data)
    return dict(entries=len(entries), properties=len(values), findings=findings,
                intact=not [f for f in findings if f["kind"] != "line-endings"])


def repair_plan(reference, live_file, live_reads):
    """Compare a structurally intact reference with the live file and live RPC reads.

    `reference`: intact bytes of the same object (reconstructed or from a trusted backup).
    `live_file`: bytes currently stored on the controller.
    `live_reads`: {prop: value} decoded from Platform 4 reads (str for text, int/float else).

    Returns the property writes that would bring the controller's memory back to the
    reference, in the order to send them, and the expected file the writer would produce.
    Nothing is sent.  Values that are runtime state (present value 85) are excluded.
    """
    layout = layout_of(reference)
    _, ref_values, _ = load(reference)
    live_diag = diagnose(live_file)
    runtime = {85}
    writes = []
    for prop in dict.fromkeys(e.prop for e in layout):
        if prop in runtime or prop not in live_reads:
            continue
        rows = ref_values[prop]
        if set(rows) - {0} or len(rows.get(0, [])) > 1:
            continue  # indexed or multi-valued: out of scope for scalar repair
        want = (rows.get(0) or [b""])[0].decode("utf8")
        have = live_reads[prop]
        kind = next(e.kind for e in layout if e.prop == prop)
        if kind == "I":
            if have != want:
                writes.append(dict(property=prop, dtype=10, before=have, after=want))
        elif isinstance(have, int) and re.fullmatch(r"-?\d+", want) and int(want) != have:
            writes.append(dict(property=prop, dtype=29 if kind == "O" else None,
                               before=have, after=int(want)))
    # Swallowed headers are restored first, the carrier text property last, so that every
    # intermediate rewrite already contains the restored configuration.
    carriers = {f["property"] for f in live_diag["findings"] if f["kind"] == "swallowed-header"}
    writes.sort(key=lambda w: w["property"] in carriers)
    expected = save(layout, stored_from(layout))
    return dict(status="EXPERIMENTAL", offline=True, live=live_diag, writes=writes,
                expected_file=expected)
