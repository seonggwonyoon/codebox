#!/usr/bin/env python3
"""Two-pass, single-source RV32IM assembler for the DE10-Lite course layout."""
import argparse
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from expressions import AsmError, NAME, expression, literal
from rv32 import checked, count, instruction_words, li_value

TEXT_START = 0x00010000
STACK_TOP = 0x00040000
RAM_END = 0x04000000
SECTIONS = {".text": "T", ".data": "D", ".bss": "B"}
BUILTINS = {"TEXT_START", "_data_start", "_bss_start", "_bss_end", "_stack_top"}
WIDTH = {".byte": 1, ".half": 2, ".word": 4}
LABEL = re.compile(rf"^\s*({NAME})\s*:")
DATA = set(WIDTH) | {".ascii", ".asciz", ".align", ".space"}


@dataclass(frozen=True)
class Line:
    number: int
    source: str
    op: str
    args: tuple = ()


@dataclass
class Result:
    image: bytes
    listing: str
    symbols: dict
    warnings: list


@contextmanager
def at_line(number):
    try:
        yield
    except AsmError as exc:
        if not hasattr(exc, "line"):
            exc.line = number
        raise


def split_outside(text, separator):
    """Preserve commas, comment marks and escaped quotes inside literals."""
    parts, start, quote, escaped = [], 0, "", False
    for i, char in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == separator:
            parts.append(text[start:i].strip())
            if separator == "#":
                return parts
            start = i+1
    if quote:
        raise AsmError("unterminated quoted literal")
    parts.append(text[start:].strip())
    return parts


def parse(source):
    sections = {s: [] for s in SECTIONS}
    section = ".text"
    equs, globals_, names = {}, {}, set(BUILTINS)

    def define(name):
        if not re.fullmatch(NAME, name):
            raise AsmError(f"invalid symbol name: {name}")
        if name in names:
            raise AsmError(f"duplicate symbol: {name}")
        names.add(name)

    for n, raw in enumerate(source.lstrip("\ufeff").splitlines(), 1):
        with at_line(n):
            code = split_outside(raw, "#")[0]
            while match := LABEL.match(code):
                name = match[1]
                define(name)
                sections[section].append(Line(n, raw, ":", (name,)))
                code = code[match.end():].strip()
            if not code:
                continue
            fields = code.split(None, 1)
            op = fields[0].lower()
            args = tuple(split_outside(fields[1], ",")) if len(fields) == 2 else ()
            if any(not arg for arg in args):
                raise AsmError("empty operand")
            line = Line(n, raw, op, args)
            if op in SECTIONS:
                count(op, args, 0)
                section = op
            elif op == ".equ":
                count(op, args, 2)
                define(args[0])
                equs[args[0]] = line
            elif op in (".globl", ".global"):
                count(op, args, 1)
                if not re.fullmatch(NAME, args[0]):
                    raise AsmError(f"invalid global symbol: {args[0]}")
                globals_[args[0]] = line
            else:
                if op.startswith(".") and op not in DATA:
                    raise AsmError(f"unknown directive: {op}")
                if section == ".bss" and op not in (".align", ".space"):
                    raise AsmError(".bss only accepts .space and .align")
                if section == ".data" and op not in DATA:
                    raise AsmError("instruction outside .text")
                sections[section].append(line)
    return sections, equs, globals_


def resolver(symbols, equs):
    active = set()

    def get(name):
        if name in symbols:
            return symbols[name]
        if name not in equs:
            raise AsmError(f"undefined symbol: {name}")
        if name in active:
            raise AsmError(f"cyclic .equ: {name}")
        active.add(name)
        try:
            with at_line(equs[name].number):
                return expression(equs[name].args[1], get)
        finally:
            active.remove(name)
    return get


def align(addr, boundary):
    return (addr + boundary - 1) & -boundary


def strings(line):
    if not line.args:
        raise AsmError(f"{line.op} needs a string")
    end = b"\0" if line.op == ".asciz" else b""
    return b"".join(literal(arg, '"') + end for arg in line.args)


def line_size(line, address, lookup, long_li):
    op, args = line.op, line.args
    if op == ".space":
        count(op, args, 1)
        return checked(expression(args[0], lookup), 0, RAM_END, ".space size")
    if op == ".align":
        count(op, args, 1)
        exponent = checked(expression(args[0], lookup), 0, 31, ".align exponent")
        return align(address, 1 << exponent) - address
    if op in WIDTH:
        if not args:
            raise AsmError(f"{op} needs at least one value")
        return WIDTH[op] * len(args)
    if op in (".ascii", ".asciz"):
        return len(strings(line))

    if address % 4:
        raise AsmError(f"unaligned instruction address 0x{address:x}")
    if op == "la" or (op == "li" and line.number in long_li):
        return 8
    return 4


def layout(sections, equs, long_li):
    """Assign addresses in section order using the current sizes of li instructions."""
    address = TEXT_START
    symbols = {"TEXT_START": TEXT_START, "_stack_top": STACK_TOP}
    kinds = {"TEXT_START": "T", "_stack_top": "="}
    lookup = resolver(symbols, equs)
    rows = {section: [] for section in SECTIONS}

    for section, kind in SECTIONS.items():
        if section != ".text":
            address = align(address, 16)
            start_symbol = "_data_start" if section == ".data" else "_bss_start"
            symbols[start_symbol] = address
            kinds[start_symbol] = kind

        for line in sections[section]:
            if line.op == ":":
                label = line.args[0]
                symbols[label] = address
                kinds[label] = kind
                continue
            with at_line(line.number):
                size = line_size(line, address, lookup, long_li)
                rows[section].append((address, size, line))
                address += size
                if address > RAM_END:
                    raise AsmError("section exceeds the DE10-Lite SDRAM address range")
    symbols["_bss_end"] = address
    kinds["_bss_end"] = "B"
    return rows, symbols, kinds


def plan(sections, equs):
    # Start with long li instructions. Shortening one can move a later label.
    immediates = [line for line in sections[".text"] if line.op == "li"]
    long_li = frozenset(line.number for line in immediates)
    seen = set()
    while long_li not in seen:
        seen.add(long_li)
        rows, symbols, kinds = layout(sections, equs, long_li)
        lookup = resolver(symbols, equs)
        next_long = set()
        for line in immediates:
            with at_line(line.number):
                if not -2048 <= li_value(line.args, lookup) <= 2047:
                    next_long.add(line.number)
        if next_long == long_li:
            return rows, symbols, kinds
        long_li = frozenset(next_long)
    raise AsmError("li widths depend cyclically on label addresses")


def data_bytes(line, size, get):
    if line.op in (".space", ".align"):
        return bytes(size)
    if line.op in (".ascii", ".asciz"):
        return strings(line)
    width = WIDTH[line.op]
    high = (1 << (8*width)) - 1
    low = -(1 << (8*width - 1))
    out = bytearray()
    for arg in line.args:
        value = checked(expression(arg, get), low, high, line.op)
        out.extend((value & high).to_bytes(width, "little"))
    return bytes(out)


def encode_line(line, address, size, lookup):
    if line.op in DATA:
        return data_bytes(line, size, lookup)
    words = instruction_words(line.op, line.args, address, lookup)
    return b"".join(word.to_bytes(4, "little") for word in words)


def assemble(source):
    sections, constants, globals_ = parse(source)
    rows, symbols, kinds = plan(sections, constants)
    lookup = resolver(symbols, constants)
    for name, line in constants.items():
        with at_line(line.number):
            symbols[name] = lookup(name)
            kinds[name] = "="
    for name, line in globals_.items():
        with at_line(line.number):
            lookup(name)

    image = bytearray()
    listing = []
    warnings = []

    def emit(data, source_text):
        address = TEXT_START + len(image)
        image.extend(data)
        for offset in range(0, len(data), 4):
            chunk = data[offset:offset + 4]
            if len(chunk) == 4:
                value = f"{int.from_bytes(chunk, 'little'):08X}"
            else:
                value = chunk.hex(" ").upper()
            listing.append(f"{address + offset:08X}  {value:<11} {source_text}".rstrip())
            source_text = ""

    for section in (".text", ".data"):
        if section == ".data":
            padding = symbols["_data_start"] - (TEXT_START + len(image))
            emit(bytes(padding), "# text → data (0 padding)")
        for address, size, line in rows[section]:
            with at_line(line.number):
                if address % WIDTH.get(line.op, 1):
                    warnings.append(f"line {line.number}: unaligned {line.op} at 0x{address:x}")
                data = encode_line(line, address, size, lookup)
                if len(data) != size:
                    raise AsmError("layout size and encoded size differ")
                emit(data, line.source)

    listing.extend(("", "SYMBOLS", "NAME                             VALUE     SECTION  GLOBAL"))
    for name in sorted(symbols):
        flag = " G" if name in globals_ else ""
        listing.append(f"{name:<32} {symbols[name] & 0xffffffff:08X}  {kinds[name]}{flag}")
    return Result(bytes(image), "\n".join(listing) + "\n", symbols, warnings)


def publish(binary, listing, result):
    """Stage both completed outputs in their destination directories; publish the bin last."""
    staged = []
    try:
        for path, payload in ((listing, result.listing.encode("utf-8")), (binary, result.image)):
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as f:
                staged.append((Path(f.name), path))
                f.write(payload)
        for temporary, target in staged:
            os.replace(temporary, target)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="UTF-8 assembly source")
    parser.add_argument("-o", "--output", type=Path, help="raw binary (default: input name with .bin)")
    parser.add_argument("--listing", type=Path, help="listing path (default: output name with .lst)")
    args = parser.parse_args()
    binary = args.output or args.source.with_suffix(".bin")
    listing = args.listing or binary.with_suffix(".lst")
    try:
        paths = [p.resolve() for p in (args.source, binary, listing)]
        if len(set(paths)) != 3 or any(p.is_dir() for p in paths[1:]):
            raise AsmError("source, binary and listing need distinct file paths")
        result = assemble(args.source.read_text(encoding="utf-8-sig"))
        publish(binary, listing, result)
    except (AsmError, OSError, UnicodeError) as exc:
        line = getattr(exc, "line", None)
        where = f"{args.source}:{line}" if line else str(args.source)
        print(f"{where}: error: {exc}", file=sys.stderr)
        return 1
    for warning in result.warnings:
        print(f"{args.source}: warning: {warning}", file=sys.stderr)
    print(f"{binary}  {len(result.image)} bytes   load/PC 0x{TEXT_START:08X}   listing {listing}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
