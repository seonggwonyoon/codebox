"""RV32I, M, Zicsr and machine-mode instruction encoding."""
import re
from expressions import AsmError, NAME, expression, tokens

ABI = "zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6".split()
REG = {name: i for i, name in enumerate(ABI)}
REG.update({f"x{i}": i for i in range(32)}, fp=8)
CSR = dict(mstatus=0x300, mie=0x304, mtvec=0x305, mscratch=0x340, mepc=0x341,
           mcause=0x342, mtval=0x343, mip=0x344, mhartid=0xF14)
R = {op: (f3, 0) for f3, op in enumerate("add sll slt sltu xor srl or and".split())}
R.update(sub=(0, 0x20), sra=(5, 0x20))
R.update({op: (f3, 1) for f3, op in enumerate("mul mulh mulhsu mulhu div divu rem remu".split())})
UPPER = {"lui": 0x37, "auipc": 0x17}
I = dict(addi=0, slti=2, sltiu=3, xori=4, ori=6, andi=7)
SHIFT = dict(slli=1, srli=5, srai=5)
LOAD = dict(lb=0, lh=1, lw=2, lbu=4, lhu=5)
STORE = dict(sb=0, sh=1, sw=2)
BRANCH = dict(beq=0, bne=1, blt=4, bge=5, bltu=6, bgeu=7)
CSROP = dict(csrrw=1, csrrs=2, csrrc=3, csrrwi=5, csrrsi=6, csrrci=7)
FIXED = dict(ecall=0x00000073, ebreak=0x00100073, fence=0x0ff0000f,
             mret=0x30200073, wfi=0x10500073)


def checked(value, low, high, what):
    if not low <= value <= high:
        raise AsmError(f"{what} {value} outside [{low}, {high}]")
    return value


def count(op, args, n):
    if len(args) != n:
        raise AsmError(f"{op} expects {n} operands, got {len(args)}")


def reg(name):
    try:
        return REG[name.lower()]
    except KeyError:
        raise AsmError(f"invalid register: {name}") from None


def imm_pair(value):
    hi = (value + 0x800) >> 12
    return hi & 0xfffff, value - (hi << 12)


def li_value(args, lookup):
    count("li", args, 2)
    return checked(expression(args[1], lookup), -(1 << 31), 0xffffffff, "32-bit immediate")


def memory(text, lookup):
    match = re.fullmatch(r"(.*?)\(\s*([A-Za-z0-9]+)\s*\)\s*", text)
    if not match:
        raise AsmError(f"expected offset(base): {text}")
    imm = expression(match[1].strip() or "0", lookup)
    return reg(match[2]), checked(imm, -2048, 2047, "memory offset") & 0xfff


def offset(text, lookup, pc, bits):
    value = expression(text, lookup)
    if any(re.fullmatch(NAME, tok) for tok in tokens(text)):
        value -= pc
    checked(value, -(1 << (bits-1)), (1 << (bits-1))-2, "PC-relative offset")
    if value & 1:
        raise AsmError(f"odd PC-relative offset: {value}")
    return value


def pack_i(opcode, funct3, rd, rs1, immediate):
    return ((immediate & 0xfff) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def pack_u(op, rd, immediate):
    return ((immediate & 0xfffff) << 12) | (rd << 7) | UPPER[op]


def jump_bits(displacement):
    # J immediate, from bit 31 down: imm[20 | 10:1 | 11 | 19:12].
    return (((displacement >> 20) & 1) << 31
            | ((displacement >> 1) & 0x3ff) << 21
            | ((displacement >> 11) & 1) << 20
            | ((displacement >> 12) & 0xff) << 12)


def branch_bits(displacement):
    # B immediate is split around the register fields: imm[12 | 10:5] and imm[4:1 | 11].
    return (((displacement >> 12) & 1) << 31
            | ((displacement >> 5) & 0x3f) << 25
            | ((displacement >> 1) & 0xf) << 8
            | ((displacement >> 11) & 1) << 7)


def encode(op, operands, pc, lookup):
    if op in FIXED:
        count(op, operands, 0)
        return FIXED[op]

    if op in UPPER:
        count(op, operands, 2)
        rd, immediate = operands
        value = checked(expression(immediate, lookup), -(1 << 19), 0xfffff, "U immediate")
        return pack_u(op, reg(rd), value)

    if op == "jal":
        count(op, operands, 2)
        rd, target = operands
        displacement = offset(target, lookup, pc, 21)
        return jump_bits(displacement) | (reg(rd) << 7) | 0x6f

    if op in BRANCH:
        count(op, operands, 3)
        rs1, rs2, target = operands
        displacement = offset(target, lookup, pc, 13)
        return (branch_bits(displacement) | (reg(rs2) << 20) | (reg(rs1) << 15)
                | (BRANCH[op] << 12) | 0x63)

    if op in LOAD or op in STORE or op == "jalr":
        count(op, operands, 2)
        register, address = operands
        rs1, immediate = memory(address, lookup)
        if op in STORE:
            rs2 = reg(register)
            return ((immediate >> 5) << 25 | rs2 << 20 | rs1 << 15
                    | STORE[op] << 12 | (immediate & 0x1f) << 7 | 0x23)
        if op == "jalr":
            return pack_i(0x67, 0, reg(register), rs1, immediate)
        return pack_i(0x03, LOAD[op], reg(register), rs1, immediate)

    if op in R:
        count(op, operands, 3)
        rd, rs1, rs2 = map(reg, operands)
        funct3, funct7 = R[op]
        return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | 0x33

    if op in I or op in SHIFT:
        count(op, operands, 3)
        rd, rs1, immediate = operands
        value = expression(immediate, lookup)
        if op in SHIFT:
            value = checked(value, 0, 31, "shift amount")
            if op == "srai":
                value |= 0x400
            funct3 = SHIFT[op]
        else:
            value = checked(value, -2048, 2047, "I immediate")
            funct3 = I[op]
        return pack_i(0x13, funct3, reg(rd), reg(rs1), value)

    if op in CSROP:
        count(op, operands, 3)
        rd, csr_name, source = operands
        csr = CSR.get(csr_name.lower())
        if csr is None:
            csr = checked(expression(csr_name, lookup), 0, 4095, "CSR")
        if op.endswith("i"):
            rs1 = checked(expression(source, lookup), 0, 31, "CSR uimm")
        else:
            rs1 = reg(source)
        return pack_i(0x73, CSROP[op], reg(rd), rs1, csr)

    raise AsmError(f"unknown instruction: {op}")


# Integers in these templates select input operands. Strings supply fixed operands.
PSEUDO = {
    "mv": (2, "addi", (0, 1, "0")), "nop": (0, "addi", ("x0", "x0", "0")),
    "not": (2, "xori", (0, 1, "-1")), "neg": (2, "sub", (0, "x0", 1)),
    "j": (1, "jal", ("x0", 0)), "call": (1, "jal", ("ra", 0)),
    "ret": (0, "jalr", ("x0", "0(ra)")),
    "beqz": (2, "beq", (0, "x0", 1)), "bnez": (2, "bne", (0, "x0", 1)),
    "bltz": (2, "blt", (0, "x0", 1)), "bgtz": (2, "blt", ("x0", 0, 1)),
    "bgt": (3, "blt", (1, 0, 2)), "ble": (3, "bge", (1, 0, 2)),
    "bgtu": (3, "bltu", (1, 0, 2)), "bleu": (3, "bgeu", (1, 0, 2)),
    "csrr": (2, "csrrs", (0, 1, "x0")), "csrw": (2, "csrrw", ("x0", 0, 1)),
    "csrs": (2, "csrrs", ("x0", 0, 1)),
    "csrsi": (2, "csrrsi", ("x0", 0, 1)), "csrci": (2, "csrrci", ("x0", 0, 1)),
}


def instruction_words(op, operands, pc, lookup):
    if op in ("li", "la"):
        count(op, operands, 2)
        rd = reg(operands[0])
        if op == "li":
            value = li_value(operands, lookup)
            if -2048 <= value <= 2047:
                return [pack_i(0x13, 0, rd, 0, value)]
            upper = "lui"
        else:
            value = expression(operands[1], lookup) - pc
            upper = "auipc"
        hi, lo = imm_pair(value)
        return [pack_u(upper, rd, hi), pack_i(0x13, 0, rd, rd, lo)]

    if op in PSEUDO:
        expected_count, real_op, template = PSEUDO[op]
        count(op, operands, expected_count)
        operands = tuple(operands[field] if isinstance(field, int) else field for field in template)
        op = real_op
    elif op == "jal" and len(operands) == 1:
        operands = ("ra", operands[0])
    elif op == "jr":
        count(op, operands, 1)
        op, operands = "jalr", ("x0", f"0({operands[0]})")
    return [encode(op, operands, pc, lookup)]
