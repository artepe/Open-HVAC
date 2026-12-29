"""A small ARM library made by hand for the tests. It has the form of a function block, but none of its code."""

import struct

# create() makes a block with the pins A and Output and the internal variable m_Runs.
# execute() sets Output = A + A with FPA instructions and counts its calls in m_Runs.
# total(n) adds the numbers 1..n in a loop. fetch(address) and place(address, word) move one word.
CODE = """
e92d4030 e3a0001c e59fc044 e1a0e00f e1a0f00c e1a04000 e3a00078 e59fc030 e1a0e00f e1a0f00c e1a05000 e59f1028
e3a02078 e59fc01c e1a0e00f e1a0f00c e5845018 e3a00002 e5c40014 e1a00004 e8bd8030 00000000 00000000 00000000
e5901018 ed910107 ee000100 ed810111 e591206c e2922001 e581206c e3a00000 e1a0f00e
e3a01000 e3500000 01a00001 01a0f00e e0811000 e2400001 eafffff9
e5900000 e1a0f00e e5801000 e1a0f00e
"""
SYMBOLS = dict(create=0, execute=0x60, total=0x84, fetch=0xA0, place=0xA8)
IMPORTS = {"OSDEP_MEM_Malloc": 0x54, "memcpy": 0x58}  # places of their addresses in the code
TABLE = 0x5C  # place of the address of the pin table
START = 0x80


def library(extra=b"", imports=()):
    """The whole file. `extra` is more code with the name "extra", and `imports` adds unused functions."""
    body = bytearray(b"".join(struct.pack("<I", int(word, 16)) for word in CODE.split()))
    symbols, relocations = dict(SYMBOLS), []
    if extra:
        symbols["extra"] = len(body)
        body += extra
    names = len(body)
    body += b"A\0Output\0m_Runs\0".ljust(16, b"\0")
    table = len(body)
    for direction, name, kind in ((0, 0, 8), (1, 2, 8), (3, 9, 4)):
        relocations.append((START + len(body) + 4, 23))
        body += struct.pack("<B3xI12xI16x", direction, START + names + name, kind)
    struct.pack_into("<I", body, TABLE, START + table)
    relocations.append((START + TABLE, 23))

    order = [*symbols, *IMPORTS, *imports]
    texts, entries = b"\0", bytes(16)
    for name in order:
        own = name in symbols
        entries += struct.pack("<IIIBBH", len(texts), START + symbols[name] if own else 0, 0, 0x12, 0, int(own))
        texts += name.encode() + b"\0"
    relocations += [(START + place, order.index(name) + 1 << 8 | 2) for name, place in IMPORTS.items()]
    for name in imports:
        relocations.append((START + len(body), order.index(name) + 1 << 8 | 22))
        body += bytes(4)

    parts = {}
    for tag, data in ((6, entries), (5, texts.ljust(-(-len(texts) // 4) * 4, b"\0")),
                      (4, struct.pack("<2I", 1, len(order) + 1) + bytes(4 * (len(order) + 2))),
                      (17, b"".join(struct.pack("<II", *r) for r in relocations))):
        parts[tag] = START + len(body), len(data)
        body += data
    dynamic = START + len(body)
    tags = [(tag, place) for tag, (place, _) in parts.items()] + [(18, parts[17][1]), (0, 0)]
    body += b"".join(struct.pack("<II", *t) for t in tags)
    size = START + len(body)
    header = b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 3, 40, 1, 0, 52, 0, 0, 52, 32, 2, 0, 0, 0)
    loads = struct.pack("<8I", 1, 0, 0, 0, size, size + 64, 7, 0x1000)
    header += loads + struct.pack("<8I", 2, dynamic, dynamic, dynamic, 8 * len(tags), 8 * len(tags), 6, 4)
    return header.ljust(START, b"\0") + bytes(body)
