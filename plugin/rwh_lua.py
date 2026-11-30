"""Read the Lua tables that WoW writes to SavedVariables, without running them. Also decode Auctionator's CBOR.

A SavedVariables file is a list of top-level assignments, NAME = value. A value is a table, a string, a number,
true, false or nil. Nothing here evaluates Lua: a value of any other shape raises LuaError.
"""
import re
import struct

MAX_BYTES = 64 * 1024 * 1024  # The largest SavedVariables file read.
MAX_DEPTH = 200


class LuaError(ValueError):
    pass


_SPACE = re.compile(rb"(?:\s+|--[^\n]*)*")
_NUMBER = re.compile(rb"-?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_]*")
_PLAIN = re.compile(rb'[^"\\\n]+')
_ESCAPES = {ord("n"): b"\n", ord("t"): b"\t", ord("r"): b"\r", ord("a"): b"\a", ord("b"): b"\b", ord("f"): b"\f",
            ord("v"): b"\v", ord("\\"): b"\\", ord('"'): b'"', ord("'"): b"'", ord("\n"): b"\n"}


def _text(raw):
    """A string as str when it is UTF-8, else as bytes, such as Auctionator's CBOR."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw


class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def space(self):
        self.at = _SPACE.match(self.data, self.at).end()

    def fail(self, what):
        raise LuaError(f"{what} at byte {self.at}")

    def value(self, depth=0):
        if depth > MAX_DEPTH:
            self.fail("tables nested too deep")
        self.space()
        data, at = self.data, self.at
        char = data[at:at + 1]
        if char == b"{":
            return self.table(depth)
        if char == b'"':
            return self.string()
        if found := _NUMBER.match(data, at):
            self.at = found.end()
            word = found.group()
            if b"x" in word.lower():
                return int(word, 16)
            return float(word) if any(c in word for c in b".eE") else int(word)
        if found := _NAME.match(data, at):
            self.at = found.end()
            word = found.group()
            if word in (b"true", b"false", b"nil"):
                return {b"true": True, b"false": False, b"nil": None}[word]
        self.fail("a value Rook does not read")

    def string(self):
        data, parts = self.data, []
        self.at += 1
        while True:
            if found := _PLAIN.match(data, self.at):
                parts.append(found.group())
                self.at = found.end()
            char = data[self.at:self.at + 1]
            if char == b'"':
                self.at += 1
                return _text(b"".join(parts))
            if char != b"\\":
                self.fail("an unfinished string")
            code = data[self.at + 1] if self.at + 1 < len(data) else None
            if code is not None and 48 <= code <= 57:  # \ddd, up to three decimal digits.
                digits = re.match(rb"\d{1,3}", data[self.at + 1:self.at + 4]).group()
                if int(digits) > 255:
                    self.fail("a bad string escape")
                parts.append(bytes([int(digits)]))
                self.at += 1 + len(digits)
            elif code in _ESCAPES:
                parts.append(_ESCAPES[code])
                self.at += 2
            else:
                self.fail("a bad string escape")

    def table(self, depth):
        self.at += 1
        result, index = {}, 1
        while True:
            self.space()
            char = self.data[self.at:self.at + 1]
            if char == b"}":
                self.at += 1
                return result
            if char == b"[":
                self.at += 1
                key = self.value(depth + 1)
                self.space()
                if self.data[self.at:self.at + 1] != b"]":
                    self.fail("a key without ]")
                self.at += 1
                self.expect(b"=")
                result[key] = self.value(depth + 1)
            elif ((found := _NAME.match(self.data, self.at)) and found.group() not in (b"true", b"false", b"nil")
                  and self.data[(after := _SPACE.match(self.data, found.end()).end()):after + 1] == b"="):
                self.at = found.end()
                self.expect(b"=")
                result[found.group().decode()] = self.value(depth + 1)
            else:
                result[index] = self.value(depth + 1)
                index += 1
            self.space()
            if self.data[self.at:self.at + 1] in (b",", b";"):
                self.at += 1
            elif self.data[self.at:self.at + 1] != b"}":
                self.fail("a table entry without , or }")

    def expect(self, token):
        self.space()
        if self.data[self.at:self.at + len(token)] != token:
            self.fail(f"no {token.decode()}")
        self.at += len(token)


def loads(data, names=None):
    """Every top-level assignment in data (bytes or str) as {name: value}. With names, only those are read: each
    one's value is found by its line and parsed alone, so a large file costs only the parts asked for."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if names is not None:
        out = {}
        for name in names:
            found = re.search(rb"(?m)^" + re.escape(name.encode()) + rb"\s*=", data)
            if found:
                reader = _Reader(data)
                reader.at = found.end()
                out[name] = reader.value()
        return out
    reader, out = _Reader(data), {}
    while True:
        reader.space()
        if reader.at >= len(data):
            return out
        found = _NAME.match(data, reader.at)
        if not found:
            reader.fail("no variable name")
        reader.at = found.end()
        reader.expect(b"=")
        out[found.group().decode()] = reader.value()


def load(path, names=None):
    """loads() for a file. A file over MAX_BYTES raises LuaError."""
    with open(path, "rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise LuaError(f"{path} is larger than {MAX_BYTES // 1024 // 1024} MB")
    return loads(data, names)


def as_list(table):
    """A Lua array table {1: a, 2: b} as a Python list, in order. Other keys are left out."""
    if not isinstance(table, dict):
        return []
    out, index = [], 1
    while index in table:
        out.append(table[index])
        index += 1
    return out


def cbor(data):
    """Decode one CBOR item, as LibCBOR writes it for Auctionator. Raises LuaError on bad input."""
    if isinstance(data, str):
        data = data.encode("latin-1")
    value, at = _cbor(data, 0, 0)
    return value


def _cbor(data, at, depth):
    if depth > MAX_DEPTH or at >= len(data):
        raise LuaError("bad CBOR data")
    head = data[at]
    major, info, at = head >> 5, head & 31, at + 1
    if major == 7:
        if info == 20:
            return False, at
        if info == 21:
            return True, at
        if info in (22, 23):
            return None, at
        sizes = {25: (2, ">e"), 26: (4, ">f"), 27: (8, ">d")}
        if info in sizes:
            size, form = sizes[info]
            return struct.unpack(form, data[at:at + size])[0], at + size
        raise LuaError("bad CBOR data")
    if info < 24:
        length = info
    elif info <= 27:
        size = 1 << (info - 24)
        length, at = int.from_bytes(data[at:at + size], "big"), at + size
    else:
        raise LuaError("CBOR of indefinite length is not read")
    if major == 0:
        return length, at
    if major == 1:
        return -1 - length, at
    if major in (2, 3):
        return _text(data[at:at + length]), at + length  # LibCBOR writes every Lua string as bytes.
    if major == 4:
        items = []
        for _ in range(length):
            item, at = _cbor(data, at, depth + 1)
            items.append(item)
        return items, at
    if major == 5:
        items = {}
        for _ in range(length):
            key, at = _cbor(data, at, depth + 1)
            items[key], at = _cbor(data, at, depth + 1)
        return items, at
    return _cbor(data, at, depth + 1)  # Major 6, a tag: the value it wraps.
