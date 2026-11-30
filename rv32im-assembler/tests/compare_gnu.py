#!/usr/bin/env python3
"""Independent gas/ld/objcopy/nm comparison, including every original example."""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "riscv64-unknown-elf-"
# gas normally omits ADDI when the low 12 bits are zero. The handout requires it.
COURSE_LI = r"""
.option norvc
.option nopic
.option norelax
.macro course_li rd, value:vararg
  .if ((\value) >= -2048) && ((\value) <= 2047)
    addi \rd, zero, (\value)
  .else
    lui \rd, %hi(\value)
    addi \rd, \rd, %lo(\value)
  .endif
.endm
"""


def run(argv):
    return subprocess.check_output(list(map(str, argv)), text=True).strip()


def gnu_image(source, work, prefix):
    text = source.read_text(encoding="utf-8-sig")
    # Only the mnemonic is renamed. GNU tools still evaluate the original
    # expressions, choose the branch fields, relocate labels, and emit all data.
    adapted = re.sub(r"(?m)^([ \t]*(?:[\w.]+:[ \t]*)?)li(?=[ \t])", r"\1course_li", text)
    gas_src, obj = work/"oracle.s", work/"oracle.o"
    elf, raw = work/"oracle.elf", work/"oracle.bin"
    gas_src.write_text(COURSE_LI + adapted, encoding="utf-8")
    run([prefix+"as", "-march=rv32im_zicsr", "-mabi=ilp32", "-mno-relax", "-o", obj, gas_src])
    run([prefix+"ld", "-m", "elf32lriscv", "--no-relax", "--no-warn-rwx-segments",
         "-T", ROOT/"tests/course.ld", "-o", elf, obj])
    run([prefix+"objcopy", "-O", "binary", "-j", ".image", elf, raw])
    nm = run([prefix+"nm", "-an", elf])
    symbols = {name: int(addr, 16) for addr, name in
               re.findall(r"(?m)^([0-9a-fA-F]+)\s+\w\s+([\w.]+)$", nm)}
    return raw.read_bytes(), symbols


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", default=PREFIX, help="GNU tool prefix, may be an absolute path")
    args = parser.parse_args()
    print(run([args.prefix+"as", "--version"]).splitlines()[0])
    for source in [*sorted((ROOT/"examples").glob("asm_example*.s")), ROOT/"tests/isa56.s"]:
        with tempfile.TemporaryDirectory() as path:
            work = Path(path)
            actual = work/"prog.bin"
            run([sys.executable, ROOT/"assembler.py", source, "-o", actual])
            expected, gsyms = gnu_image(source, work, args.prefix)
            blob = actual.read_bytes()
            if expected != blob:
                i = next((i for i,(a,b) in enumerate(zip(expected, blob)) if a != b),
                         min(len(expected),len(blob)))
                raise SystemExit(f"{source.name}: GNU/local {len(expected)}/{len(blob)} bytes; "
                                 f"first difference at +0x{i:x}: {expected[i:i+8].hex()} / {blob[i:i+8].hex()}")
            listing = actual.with_suffix(".lst").read_text(encoding="utf-8").split("\nSYMBOLS\n")[1]
            local = {n:int(v, 16) for n,v in re.findall(r"(?m)^([\w.]+)\s+([0-9A-F]{8})\s", listing)}
            mismatches = {n:(v,gsyms.get(n)) for n,v in local.items() if gsyms.get(n) != v}
            if mismatches:
                raise SystemExit(f"{source.name}: GNU symbol mismatch: {mismatches}")
            print(f"PASS {source.name}")


if __name__ == "__main__":
    main()
