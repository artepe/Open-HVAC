"""Legacy text object format and reversible local menu previews."""
import re
from pathlib import Path
from .backup import create, digest, dump


def parse(data):
    props = {}
    row = None
    for line in data.decode("utf8").splitlines():
        header = re.fullmatch(r"!(\d+)~(.):(-?\d+);", line)
        index = re.fullmatch(r"\{(\d+);", line)
        if header:
            number, kind, count = header.groups()
            entries = {}
            props.setdefault(int(number), []).append(
                dict(kind=kind, count=int(count), entries=entries))
            row = None
        elif index and props:
            i = int(index[1])
            if i in entries:
                raise ValueError("duplicate row")
            row = entries[i] = []
        elif line.startswith("#") and line.endswith(";") and row is not None:
            if re.search(r"!\d+~.:-?\d+;", line):
                raise ValueError("embedded property header, inspect original")
            row.append(line[1:-1])
        else:
            raise ValueError("unknown object record")
    return props


def field(props, prop):
    one, = props[prop]
    return one["entries"]


def scalar(props, prop):
    value, = field(props, prop)[0]
    return value


def rows(props):
    labels, refs, params = (field(props, n) for n in (210, 211, 566))
    if labels.keys() != refs.keys() or labels.keys() != params.keys():
        raise ValueError("unmatched menu arrays")
    result = []
    for i, (label,) in labels.items():
        device, obj, prop, index = map(int, refs[i])
        result.append(dict(index=i + 1, label=label, device=device, object=obj,
                           property=prop, array_index=index, params=params[i]))
    return result


def edit(data, obj, index, before, after):
    if not after or any(ord(s) < 32 or s in ";!#{}" for s in after):
        raise ValueError("unsupported label")
    props = parse(data)
    if int(scalar(props, 75)) != obj or int(scalar(props, 79)) != 29:
        raise ValueError("wrong menu object")
    menu = rows(props)
    if index < 1 or index > len(menu) or menu[index - 1]["label"] != before:
        raise ValueError("menu row mismatch")
    lines = data.splitlines(keepends=True)
    in_labels = False
    matches = []
    for i, line in enumerate(lines):
        if line.startswith(b"!"):
            in_labels = line.startswith(b"!210~I:")
        if in_labels and line.rstrip() == ("{%d;" % (index - 1)).encode():
            matches.append(i + 1)
    pos, = matches
    old = b"#" + before.encode() + b";"
    if lines[pos].rstrip() != old:
        raise ValueError("unexpected original bytes")
    lines[pos] = b"#" + after.encode() + b";" + lines[pos][len(old):]
    return b"".join(lines)


def preview(data, obj, index, before, after, dest):
    folder = Path(dest)
    folder.mkdir(mode=0o700)
    create(folder / "original", data)
    modified = edit(data, obj, index, before, after)
    create(folder / "preview", modified)
    restored = edit((folder / "preview").read_bytes(), obj, index, after, before)
    if restored != data or (folder / "original").read_bytes() != data:
        raise ValueError("local rollback failed")
    create(folder / "restored", restored)
    report = dict(object=obj, property=210, rpc_index=index, before=before, after=after,
                  original=digest(data), preview=digest(modified), restored=digest(restored),
                  local_only=True)
    create(folder / "verification.json", dump(report))
    return report
