"""Run functions of the user's own Ouflex ARM libraries on this computer. Offline, no device access.

The legacy profile ships its function blocks and object types as small shared libraries (ARMv4 code
with FPA floating point). This module maps such a file into a private memory, translates the code that
is reached into Python and calls exported functions. Libraries come from the user's own local copies.
An instruction, relocation or imported function that has not been checked raises an error.
"""

import math
import struct

BASE = 0x10000000  # above the memory size, so a null pointer never lands inside the memory
MASK = 0xFFFFFFFF
STOP, HOST = 0xFFFFFF00, 0xF0000000
CONDITIONS = ("P[1]", "not P[1]", "P[2]", "not P[2]", "P[0]", "not P[0]", "P[3]", "not P[3]",
              "P[2] and not P[1]", "not P[2] or P[1]", "P[0] == P[3]", "P[0] != P[3]",
              "not P[1] and P[0] == P[3]", "P[1] or P[0] != P[3]", "True")
FPA_CONSTANTS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 0.5, 10.0)


class ArmError(ValueError):
    pass


def signed(n):
    return (n ^ 0x80000000) - 0x80000000


def single(n):
    """Round to binary32. Values beyond its range become infinite, as in the FPA emulator."""
    try:
        return struct.unpack("<f", struct.pack("<f", n))[0]
    except OverflowError:
        return math.copysign(math.inf, n)


def to_integer(n, rounding):
    if n != n:
        return 0x80000000
    if math.isinf(n):
        return 0x7FFFFFFF if n > 0 else 0x80000000
    n = (round, math.ceil, math.floor, math.trunc)[rounding](n)
    return max(-0x80000000, min(0x7FFFFFFF, n)) & MASK


def quotient(a, b):
    if b:
        return a / b
    return math.nan if a != a or not a else math.copysign(math.inf, a) * math.copysign(1.0, b)


class Library:
    """One mapped file: its exported symbols by name."""

    def __init__(self, name, base, symbols):
        self.name, self.base, self.symbols = name, base, symbols

    def __getitem__(self, name):
        if name not in self.symbols:
            raise ArmError(f"{self.name} has no {name}")
        return self.symbols[name]


class Machine:
    """A private 32-bit little-endian memory, sixteen registers and eight FPA registers."""

    def __init__(self, hosts=(), size=1 << 23, odd="refuse"):
        # What a word access to an odd address does. The processor turns the word around ("turn"), but its
        # operating system can correct the access ("correct"). "refuse" stops, as either result may be wrong.
        self.odd, self.odd_count = odd, 0
        self.memory = bytearray(size)
        view = memoryview(self.memory)
        self.words, self.halves, self.floats = view.cast("I"), view.cast("H"), view.cast("f")
        self.registers, self.fpa, self.flags = [0] * 16, [0.0] * 8, [0, 0, 0, 0]
        self.code, self.sizes, self.unused = {}, {}, {}
        self.top = BASE + 0x1000
        self.stack = BASE + size - 64
        self.hosts, self.libraries = {**LIBC, **dict(hosts)}, []
        self.steps, self.limit = 0, 50_000_000
        scratch = memoryview(bytearray(8))
        self.scratch = scratch.cast("I"), scratch.cast("d")
        self.context = dict(BASE=BASE, K=BASE >> 2, M=MASK, signed=signed, single=single, fix=to_integer,
                            quotient=quotient, math=math, T=self.scratch[0], D=self.scratch[1], bad=self.bad,
                            odd_load=self.odd_load, odd_store=self.odd_store)

    # Memory

    def bad(self, address):
        raise ArmError(f"unaligned access at {address:#x}")

    def odd_load(self, address):
        self.odd_count += 1
        if self.odd == "correct":
            return self.word(address)
        if self.odd != "turn":
            self.bad(address)
        value, turn = self.word(address & -4), (address & 3) * 8
        return (value >> turn | value << 32 - turn) & MASK

    def odd_store(self, address, value):
        self.odd_count += 1
        if self.odd not in ("correct", "turn"):
            self.bad(address)
        self.write(address if self.odd == "correct" else address & -4, struct.pack("<I", value))

    def allocate(self, size, align=8):
        size = max(8, (size + 7) & ~7)
        if self.unused.get(size):
            address = self.unused[size].pop()
        else:
            address = (self.top + align - 1) & ~(align - 1)
            self.top = address + size
            if self.top > self.stack - 0x40000:
                raise ArmError("out of memory")
        self.sizes[address] = size
        return address

    def release(self, address):
        if address:
            if address not in self.sizes:
                raise ArmError(f"free of an unknown address {address:#x}")
            self.unused.setdefault(self.sizes.pop(address), []).append(address)

    def read(self, address, size):
        start = address - BASE
        if not 0 <= start <= start + size <= len(self.memory):
            raise ArmError(f"read outside memory at {address:#x}")
        return bytes(self.memory[start:start + size])

    def write(self, address, data):
        start = address - BASE
        if not 0 <= start <= start + len(data) <= len(self.memory):
            raise ArmError(f"write outside memory at {address:#x}")
        self.memory[start:start + len(data)] = data

    def word(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]

    def string(self, address):
        end = self.memory.find(b"\0", address - BASE)
        if address < BASE or end < 0:
            raise ArmError(f"bad string at {address:#x}")
        return bytes(self.memory[address - BASE:end])

    def text(self, data):
        address = self.allocate(len(data) + 1)
        self.write(address, data + b"\0")
        return address

    # Libraries

    def host(self, name, function):
        """Give a Python function an address that ARM code can call."""
        address = HOST + 4 * len(self.code) + 4
        while address in self.code:
            address += 4

        def step(R, F, P, W, H, S, B):
            result = function(self, *R[:4])
            if isinstance(result, float):
                F[0] = result
            elif result is not None:
                R[0] = int(result) & MASK
            return R[14] & ~1

        self.code[address] = step
        return address

    def resolve(self, name, own, weak):
        for symbols in (own, *(lib.symbols for lib in self.libraries)):
            if name in symbols:
                return symbols[name]
        if name in self.hosts:
            function = self.hosts[name]
        elif weak:
            return 0
        else:
            def function(machine, *_):
                raise ArmError(f"the library calls {name}, which is not available here")
        address = self.host(name, function)
        self.context.setdefault("names", {})[address] = name
        return address

    def load(self, data, name="library"):
        if data[:7] != b"\x7fELF\x01\x01\x01" or struct.unpack_from("<HH", data, 16) != (3, 40):
            raise ArmError(f"{name} is not an ARM shared library")
        phoff, = struct.unpack_from("<I", data, 28)
        phsize, phnum = struct.unpack_from("<HH", data, 42)
        segments = [struct.unpack_from("<8I", data, phoff + i * phsize) for i in range(phnum)]
        loads = [s for s in segments if s[0] == 1]
        base = self.allocate(max(s[2] + s[5] for s in loads), 0x1000)
        for _, offset, address, _, filesize, memsize, _, _ in loads:
            self.write(base + address, data[offset:offset + filesize] + bytes(memsize - filesize))
        dynamic = next(s for s in segments if s[0] == 2)
        tags = {}
        for i in range(0, dynamic[5], 8):
            tag, value = struct.unpack("<II", self.read(base + dynamic[2] + i, 8))
            if not tag:
                break
            tags.setdefault(tag, value)
        count = self.word(base + tags[4] + 4)  # the hash table has one chain entry for each symbol
        table = []
        for i in range(count):
            entry = struct.unpack("<IIIBBH", self.read(base + tags[6] + 16 * i, 16))
            table.append((self.string(base + tags[5] + entry[0]).decode("ascii"), *entry[1:]))
        own = {n: base + value for n, value, _, info, _, section in table if n and section and info >> 4}
        for start, size in ((tags.get(17), tags.get(18, 0)), (tags.get(23), tags.get(2, 0))):
            for i in range(0, size, 8):
                offset, info = struct.unpack("<II", self.read(base + start + i, 8))
                symbol, kind = info >> 8, info & 255
                address, value = base + offset, self.word(base + offset)
                if kind == 23:
                    value += base
                elif kind in (2, 21, 22):
                    label, _, _, bind, _, section = table[symbol]
                    if label:
                        target = self.resolve(label, own, bind >> 4 == 2)
                    elif section:
                        target = base + table[symbol][1]
                    else:
                        raise ArmError(f"unnamed relocation in {name}")
                    value = target + (value if kind == 2 else 0)
                elif kind:
                    raise ArmError(f"unknown relocation {kind} in {name}")
                self.write(address, struct.pack("<I", value & MASK))
        library = Library(name, base, own)
        self.libraries.append(library)
        return library

    # Execution

    def call(self, address, *arguments):
        """Call a function with integer or pointer arguments and return register 0."""
        R = self.registers
        saved = R[13]
        stack = (saved or self.stack) - 4 * max(0, len(arguments) - 4)
        R[13] = stack & ~7
        for i, value in enumerate(arguments):
            if i < 4:
                R[i] = value & MASK
            else:
                self.write(R[13] + 4 * (i - 4), struct.pack("<I", value & MASK))
        R[14] = STOP
        pc, code, steps = address, self.code, 0
        state = R, self.fpa, self.flags, self.words, self.halves, self.floats, self.memory
        try:
            while pc != STOP:
                step = code.get(pc)
                if step is None:
                    step = self.translate(pc)
                pc = step(*state)
                steps += 1
                if steps > self.limit:
                    raise ArmError("the function did not finish")
        except (IndexError, ZeroDivisionError) as error:
            raise ArmError(f"memory fault near {pc:#x} ({error})") from None
        finally:
            self.steps += steps
            R[13] = saved
        return R[0]

    def translate(self, start):
        if not BASE <= start < self.top or start & 3:
            raise ArmError(f"jump outside the libraries to {start:#x}")
        lines, pc = ["def step(R, F, P, W, H, S, B):"], start
        for _ in range(200):
            word = self.word(pc)
            condition, body, ends = word >> 28, None, False
            if condition == 15:
                raise ArmError(f"unknown instruction {word:08x} at {pc:#x}")
            body, ends = Decoder(word, pc).decode()
            if condition != 14:
                lines.append(f"    if {CONDITIONS[condition]}:")
                lines.extend("        " + line for line in body or ["pass"])
            else:
                lines.extend("    " + line for line in body)
                if ends:
                    break
            pc += 4
        else:
            lines.append(f"    return {pc}")
        if lines[-1].lstrip().split(" ")[0] != "return":
            lines.append(f"    return {pc}")
        scope = {}
        exec(compile("\n".join(lines), f"arm:{start:#x}", "exec"), self.context, scope)
        self.code[start] = scope["step"]
        return scope["step"]


class Decoder:
    """Python lines for one instruction, and whether it always leaves the straight line."""

    def __init__(self, word, pc):
        self.word, self.pc = word, pc

    def bits(self, high, low):
        return self.word >> low & (1 << high - low + 1) - 1

    def fail(self):
        raise ArmError(f"unknown instruction {self.word:08x} at {self.pc:#x}")

    def reg(self, n):
        return str(self.pc + 8) if n == 15 else f"R[{n}]"

    def decode(self):
        w, kind = self.word, self.bits(27, 25)
        if w & 0x0FFFFFF0 in (0x012FFF10, 0x012FFF30):  # bx, blx
            link = [f"R[14] = {self.pc + 4}"] if w & 0x20 else []
            return [f"a = {self.reg(w & 15)}", *link, "return a & -2"], True
        if kind == 0 and w & 0x90 == 0x90:
            return self.multiply() if not w & 0x60 else self.half(), False
        if kind in (0, 1):
            return self.arithmetic()
        if kind in (2, 3):
            return self.transfer()
        if kind == 4:
            return self.block()
        if kind == 5:
            target = self.pc + 8 + ((w & 0xFFFFFF ^ 0x800000) - 0x800000) * 4 & MASK
            link = [f"R[14] = {self.pc + 4}"] if w >> 24 & 1 else []
            return [*link, f"return {target}"], True
        if self.bits(11, 8) == 1 and kind == 6:
            return self.fpa_memory(), False
        if self.bits(11, 8) == 1 and kind == 7 and not w >> 24 & 1:
            return (self.fpa_register() if w & 16 else self.fpa_arithmetic()), False
        self.fail()

    # Integers

    def shifted(self, flags=False):
        """The flexible second operand as an expression and its carry, or None if the carry stays."""
        w = self.word
        if w >> 25 & 1:
            n, turn = w & 255, self.bits(11, 8) * 2
            value = (n >> turn | n << 32 - turn) & MASK if turn else n
            return str(value), str(value >> 31) if turn else None
        kind, m = self.bits(6, 5), self.reg(w & 15)
        if w & 16:
            if flags or w & 15 == 15:
                self.fail()
            s = f"(R[{self.bits(11, 8)}] & 255)"
            return (f"({m} << {s} & M if {s} < 32 else 0)", f"({m} >> {s})", f"(signed({m}) >> min({s}, 31) & M)",
                    f"(({m} >> ({s} & 31) | {m} << 32 - ({s} & 31)) & M)")[kind], None
        n = self.bits(11, 7)
        if kind == 0:
            return (f"({m} << {n} & M)", f"({m} >> {32 - n} & 1)") if n else (m, None)
        if kind == 1:
            return (f"({m} >> {n})" if n else "0"), f"({m} >> {(n or 32) - 1} & 1)"
        if kind == 2:
            return f"(signed({m}) >> {n or 31} & M)", f"({m} >> {(n or 32) - 1} & 1)"
        if n:
            return f"(({m} >> {n} | {m} << {32 - n}) & M)", f"({m} >> {n - 1} & 1)"
        return f"(P[2] << 31 | {m} >> 1)", f"({m} & 1)"

    def arithmetic(self):
        w = self.word
        op, s, n, d = self.bits(24, 21), w >> 20 & 1, self.bits(19, 16), self.bits(15, 12)
        if 8 <= op <= 11 and not s:
            self.fail()  # status register moves
        logical = op in (0, 1, 8, 9, 12, 13, 14, 15)
        operand, carry = self.shifted(bool(s and logical))
        a = self.reg(n)
        if not s:
            result = (f"{a} & {operand}", f"{a} ^ {operand}", f"{a} - {operand} & M", f"{operand} - {a} & M",
                      f"{a} + {operand} & M", f"{a} + {operand} + P[2] & M", f"{a} - {operand} - 1 + P[2] & M",
                      f"{operand} - {a} - 1 + P[2] & M", "", "", "", "", f"{a} | {operand}", operand,
                      f"{a} & ~{operand} & M", f"~{operand} & M")[op]
            if d == 15:
                return [f"return {result} & -4" if op == 13 else f"return ({result}) & -4"], True
            return [f"R[{d}] = {result}"], False
        if d == 15 and not 8 <= op <= 11:
            self.fail()
        if logical:
            result = {0: f"{a} & {operand}", 8: f"{a} & {operand}", 1: f"{a} ^ {operand}", 9: f"{a} ^ {operand}",
                      12: f"{a} | {operand}", 13: operand, 14: f"{a} & ~{operand} & M", 15: f"~{operand} & M"}[op]
            lines = [f"t = {result}"] + ([f"P[2] = {carry}"] if carry else [])
        else:
            left, right = (operand, a) if op in (3, 7) else (a, operand)
            lines = [f"a = {left}", f"b = {right}"]
            if op in (4, 5, 11):
                lines += [f"t = a + b{' + P[2]' if op == 5 else ''}", "P[2] = t >> 32", "t &= M",
                          "P[3] = ((a ^ t) & (b ^ t)) >> 31"]
            else:
                lines += [f"t = a - b{' - 1 + P[2]' if op in (6, 7) else ''}", "P[2] = int(t >= 0)", "t &= M",
                          "P[3] = ((a ^ b) & (a ^ t)) >> 31"]
        lines += ["P[0] = t >> 31", "P[1] = int(t == 0)"]
        if not 8 <= op <= 11:
            lines.append(f"R[{d}] = t")
        return lines, False

    def multiply(self):
        w, d, n, s, m = self.word, self.bits(19, 16), self.bits(15, 12), self.bits(11, 8), self.word & 15
        if w >> 20 & 1 or w >> 24 & 15:
            self.fail()
        if self.bits(27, 22) == 0:
            extra = f" + R[{n}]" if w >> 21 & 1 else ""
            return [f"R[{d}] = R[{m}] * R[{s}]{extra} & M"]
        if self.bits(27, 23) != 1:
            self.fail()
        a, b = (f"signed(R[{x}])" if w >> 22 & 1 else f"R[{x}]" for x in (m, s))
        extra = f" + (R[{d}] << 32 | R[{n}])" if w >> 21 & 1 else ""
        return [f"t = {a} * {b}{extra}", f"R[{n}] = t & M", f"R[{d}] = t >> 32 & M"]

    def address(self, offset):
        """Lines that leave the address in `a`, and lines that write the base register back."""
        w, n = self.word, self.bits(19, 16)
        sign, base = "+" if w >> 23 & 1 else "-", self.reg(n)
        moved = base if offset == "0" else f"{base} {sign} {offset}"
        if w >> 24 & 1:
            return [f"a = {moved} & M"], [f"R[{n}] = a"] if w >> 21 & 1 else []
        if n == 15:
            self.fail()
        return [f"a = {base}"], [f"R[{n}] = {moved} & M"] if offset != "0" else []

    def transfer(self):
        w, d = self.word, self.bits(15, 12)
        if w >> 25 & 1:
            if w & 16:
                self.fail()
            kind, n, m = self.bits(6, 5), self.bits(11, 7), self.reg(w & 15)
            if kind or not n:
                offset = m if not kind and not n else self.fail()
            else:
                offset = f"({m} << {n} & M)"
        else:
            offset = str(w & 0xFFF)
        before, after = self.address(offset)
        if w >> 22 & 1:
            if d == 15:
                self.fail()
            move = f"R[{d}] = B[a - BASE]" if w >> 20 & 1 else f"B[a - BASE] = R[{d}] & 255"
            return [*before, "if a < BASE: bad(a)", move, *after], False
        if not w >> 20 & 1:
            store = f"W[(a >> 2) - K] = {self.reg(d)}"
            return [*before, f"if a & 3: odd_store(a, {self.reg(d)})", f"else: {store}", *after], False
        load = "t = odd_load(a) if a & 3 else W[(a >> 2) - K]"
        if d == 15:
            return [*before, load, *after, "return t & -4"], True
        return [*before, load, *after, f"R[{d}] = t"], False

    def half(self):
        w, d, kind = self.word, self.bits(15, 12), self.bits(6, 5)
        offset = str(w >> 4 & 0xF0 | w & 15) if w >> 22 & 1 else self.reg(w & 15)
        before, after = self.address(offset)
        load = w >> 20 & 1
        if not load and kind > 1:  # ldrd, strd
            if d & 1 or d > 12:
                self.fail()
            pair = [f"R[{d}] = W[(a >> 2) - K]", f"R[{d + 1}] = W[(a >> 2) - K + 1]"] if kind == 2 else \
                   [f"W[(a >> 2) - K] = R[{d}]", f"W[(a >> 2) - K + 1] = R[{d + 1}]"]
            return [*before, "if a & 3: bad(a)", *pair, *after]
        if d == 15:
            self.fail()
        if kind == 1:
            move = f"R[{d}] = H[(a >> 1) - 2 * K]" if load else f"H[(a >> 1) - 2 * K] = R[{d}] & 65535"
            return [*before, "if a & 1: bad(a)", move, *after]
        if kind == 2:
            return [*before, "if a < BASE: bad(a)", f"R[{d}] = (B[a - BASE] ^ 128) - 128 & M", *after]
        return [*before, "if a & 1: bad(a)", f"R[{d}] = (H[(a >> 1) - 2 * K] ^ 32768) - 32768 & M", *after]

    def block(self):
        w, n = self.word, self.bits(19, 16)
        registers = [i for i in range(16) if w >> i & 1]
        if w >> 22 & 1 or not registers or n == 15:
            self.fail()
        up, before, size = w >> 23 & 1, w >> 24 & 1, 4 * len(registers)
        start = (4 if before else 0) if up else (0 if before else 4) - size
        lines = [f"a = R[{n}] + {start} & M", "if a & 3: bad(a)", "i = (a >> 2) - K"]
        back = [f"R[{n}] = R[{n}] {'+' if up else '-'} {size} & M"] if w >> 21 & 1 else []
        if not w >> 20 & 1:
            return [*lines, *(f"W[i + {i}] = {self.reg(r)}" for i, r in enumerate(registers)), *back], False
        if n in registers:
            back = []
        loads = [f"W[i + {i}]" for i in range(len(registers))]
        lines += [f"t = {', '.join(loads)},", *back]
        lines += [f"R[{r}] = t[{i}]" for i, r in enumerate(registers) if r != 15]
        return (lines + ["return t[-1] & -4"], True) if 15 in registers else (lines, False)

    # FPA. Doubles keep their most significant word at the lower address.

    def fpa_memory(self):
        w, d = self.word, self.bits(14, 12)
        before, after = self.address(str((w & 255) * 4))
        precision = w >> 21 & 2 | w >> 15 & 1
        if precision > 1:
            self.fail()
        lines = [*before, "if a & 3: bad(a)", "i = (a >> 2) - K"]
        if w >> 20 & 1:
            lines += [f"F[{d}] = S[i]"] if not precision else ["T[1] = W[i]", "T[0] = W[i + 1]", f"F[{d}] = D[0]"]
        else:
            lines += [f"S[i] = single(F[{d}])"] if not precision else [f"D[0] = F[{d}]", "W[i] = T[1]", "W[i + 1] = T[0]"]
        return lines + after

    def fpa_operand(self):
        m = self.word & 7
        return repr(FPA_CONSTANTS[m]) if self.word & 8 else f"F[{m}]"

    def fpa_arithmetic(self):
        w, d = self.word, self.bits(14, 12)
        op, n, m = self.bits(23, 20), f"F[{self.bits(18, 16)}]", self.fpa_operand()
        precision = w >> 18 & 2 | w >> 7 & 1
        if precision > 1 or w & 0x60:
            self.fail()
        if w >> 15 & 1:
            result = {0: m, 1: f"-{m}", 2: f"abs({m})", 4: f"math.sqrt({m})"}.get(op)
        else:
            result = {0: f"{n} + {m}", 1: f"{n} * {m}", 9: f"{n} * {m}", 2: f"{n} - {m}", 3: f"{m} - {n}",
                      4: f"quotient({n}, {m})", 10: f"quotient({n}, {m})", 5: f"quotient({m}, {n})",
                      11: f"quotient({m}, {n})"}.get(op)
        if result is None:
            self.fail()
        return [f"F[{d}] = {result if precision else f'single({result})'}"]

    def fpa_register(self):
        w, op, d = self.word, self.bits(23, 21), self.bits(15, 12)
        n, m = self.bits(18, 16), self.fpa_operand()
        if op == 0 and w >> 20 & 1:
            return [f"R[{d}] = fix({m}, {self.bits(6, 5)})"]
        if op == 0:
            value = f"float(signed({self.reg(d)}))"
            return [f"F[{n}] = {value if w >> 7 & 1 else f'single({value})'}"]
        if op in (4, 5, 6, 7) and w >> 20 & 1 and d == 15:
            return [f"a = F[{n}]", f"b = {'-' if op & 1 else ''}{m}", "P[0] = int(a < b)", "P[1] = int(a == b)",
                    "P[2] = int(a >= b)", "P[3] = int(a != a or b != b)"]
        self.fail()


def clock_bytes(t):
    """A time in the form of OSDEP_GetLocalTime."""
    return struct.pack("<4BH3B", t.hour, t.minute, t.second, t.microsecond // 10000,
                       t.year, t.month, t.day, t.isoweekday())


# The part of the C library that the examined files import.

def variadic(machine, index):
    """Words of a variable argument list: registers first, then the caller's stack."""
    R = machine.registers
    while True:
        yield R[index] if index < 4 else machine.word(R[13] + 4 * (index - 4))
        index += 1


def formatted(machine, pattern, words):
    out, i = bytearray(), 0
    while i < len(pattern):
        if pattern[i] != 37:
            out.append(pattern[i])
            i += 1
            continue
        j = i + 1
        while j < len(pattern) and chr(pattern[j]) in "-+ #0123456789.lh":
            j += 1
        kind = chr(pattern[j]) if j < len(pattern) else ""
        flags = pattern[i + 1:j].decode("ascii").replace("l", "").replace("h", "")
        if kind == "%":
            out += b"%"
        elif kind == "s":
            out += (b"%" + flags.encode() + b"s") % machine.string(next(words))
        elif kind == "c":
            out.append(next(words) & 255)
        elif kind in "di" and kind:
            out += ("%" + flags + "d").encode() % signed(next(words))
        elif kind in "uxX" and kind:
            out += ("%" + flags + kind.replace("u", "d")).encode() % next(words)
        elif kind in "feg" and kind:
            high, low = next(words), next(words)
            out += ("%" + flags + kind).encode() % struct.unpack("<d", struct.pack("<II", low, high))[0]
        else:
            raise ArmError(f"unknown format %{flags}{kind}")
        i = j + 1
    return bytes(out)


def _sprintf(machine, target, pattern, *_):
    data = formatted(machine, machine.string(pattern), variadic(machine, 2))
    machine.write(target, data + b"\0")
    return len(data)


def _strcpy(machine, target, source, *_):
    machine.write(target, machine.string(source) + b"\0")
    return target


def _strncpy(machine, target, source, size, *_):
    if size:  # nothing is read for size 0, so the source may then be a null pointer
        machine.write(target, machine.string(source)[:size].ljust(size, b"\0"))
    return target


def _strcat(machine, target, source, *_):
    machine.write(target + len(machine.string(target)), machine.string(source) + b"\0")
    return target


def _memset(machine, target, value, size, *_):
    machine.write(target, bytes([value & 255]) * size)
    return target


def _memcpy(machine, target, source, size, *_):
    machine.write(target, machine.read(source, size))
    return target


def _exp(machine, high, low, *_):
    value = struct.unpack("<d", struct.pack("<II", low, high))[0]
    try:
        return math.exp(value)
    except OverflowError:
        return math.inf


LIBC = {
    "strlen": lambda machine, text, *_: len(machine.string(text)),
    "strcpy": _strcpy, "strncpy": _strncpy, "strcat": _strcat, "sprintf": _sprintf,
    "memset": _memset, "memcpy": _memcpy, "exp": _exp,
    "malloc": lambda machine, size, *_: machine.allocate(size),
    "free": lambda machine, address, *_: machine.release(address),
}
