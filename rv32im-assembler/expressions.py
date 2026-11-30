"""Small integer-expression grammar for RV32 assembly. No Python code is executed."""
import operator
import re
from functools import lru_cache


class AsmError(ValueError):
    pass


NAME = r"[A-Za-z_.][A-Za-z0-9_.]*"
NUMBER = r"(?:0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+)"
CHAR = r"'(?:\\.|[^'\\])*'"
TOKEN = re.compile(rf"{CHAR}|{NUMBER}|{NAME}|<<|>>|[()+\-*/%~&^|]")
ESCAPES = {"n": 10, "t": 9, "0": 0, "r": 13, "b": 8, "\\": 92, '"': 34, "'": 39}
PRECEDENCE = {"|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4,
              "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul,
          "|": operator.or_, "^": operator.xor, "&": operator.and_,
          "<<": operator.lshift, ">>": operator.rshift}


def literal(text, quote):
    if len(text) < 2 or text[0] != quote or text[-1] != quote:
        raise AsmError(f"expected a {quote}-quoted literal: {text}")
    result = bytearray()
    i = 1
    while i < len(text) - 1:
        c = text[i]
        i += 1
        if c == quote:
            raise AsmError("unexpected quote inside literal")
        if c == "\\":
            if i == len(text) - 1 or text[i] not in ESCAPES:
                raise AsmError(f"unknown or incomplete escape in {text}")
            result.append(ESCAPES[text[i]])
            i += 1
        elif ord(c) <= 255:
            result.append(ord(c))
        else:
            raise AsmError("literal character does not fit in one byte")
    return bytes(result)


@lru_cache(maxsize=4096)
def tokens(text):
    result = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        match = TOKEN.match(text, i)
        if not match:
            raise AsmError(f"bad expression near {text[i:]!r}")
        result.append(match.group())
        i = match.end()
    return tuple(result)


def apply_binary(op, left, right):
    if op in ("/", "%"):
        if right == 0:
            raise AsmError("division by zero")
        # Integer division in assembly expressions truncates toward zero.
        quotient = abs(left) // abs(right)
        if (left < 0) != (right < 0):
            quotient = -quotient
        return quotient if op == "/" else left - quotient * right
    if op in ("<<", ">>") and not 0 <= right <= 1024:
        raise AsmError("invalid shift count in expression")
    return BINARY[op](left, right)


def expression(text, lookup):
    items = tokens(text)
    position = 0

    def operand():
        nonlocal position
        if position == len(items):
            raise AsmError(f"incomplete expression: {text}")
        token = items[position]
        position += 1
        if token == "+":
            return operand()
        if token == "-":
            return -operand()
        if token == "~":
            return ~operand()
        if token == "(":
            value = parse(0)
            if position == len(items) or items[position] != ")":
                raise AsmError("missing closing parenthesis")
            position += 1
            return value
        if token.startswith("'"):
            data = literal(token, "'")
            if len(data) != 1:
                raise AsmError(f"expected one character: {token}")
            return data[0]
        if token[0].isdigit():
            base = 0 if token.lower().startswith(("0x", "0b")) else 10
            return int(token, base)
        if re.fullmatch(NAME, token):
            return lookup(token)
        raise AsmError(f"unexpected token {token!r}")

    def parse(min_precedence):
        nonlocal position
        left = operand()
        while position < len(items):
            op = items[position]
            precedence = PRECEDENCE.get(op, -1)
            if precedence < min_precedence:
                break
            position += 1
            right = parse(precedence + 1)
            left = apply_binary(op, left, right)
        return left

    value = parse(0)
    if position != len(items):
        raise AsmError(f"unexpected token {items[position]!r} in {text!r}")
    return value
