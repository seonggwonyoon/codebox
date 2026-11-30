"""Run with python3 -m unittest discover -s tests -v (no third-party packages)."""
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from assembler import assemble, AsmError


def words(source, n):
    return struct.unpack_from("<" + "I"*n, assemble(source).image)


class Encoding(unittest.TestCase):
    def test_all_56_real_opcodes(self):
        source = (ROOT / "tests" / "isa56.s").read_text()
        expected = [int(word, 16) for word in re.findall(r"# (0x[0-9a-fA-F]{8})$", source, re.M)]
        actual = struct.unpack("<56I", assemble(source).image)
        self.assertEqual(list(actual), expected)

    def test_published_listing(self):
        asm = """.equ LEDR,0xff200000
.globl _start
_start: li sp, _stack_top
li t0, LEDR
la t1, count
loop: lw t2, (t1)
addi t2,t2,1
sw t2,0(t1)
sw t2,0(t0)
j loop
.data
count: .word 0
"""
        self.assertEqual(words(asm, 13), (
            0x00040137, 0x00010113, 0xff2002b7, 0x00028293, 0x00000317, 0x02030313,
            0x00032383, 0x00138393, 0x00732023, 0x0072a023, 0xff1ff06f, 0, 0))

    def test_pdf_store_branch_and_immediate_rounding(self):
        self.assertEqual(words("sw t0,8(sp)\nbeq a0,a1,+8\nli t0,0x12345fff", 4),
                         (0x00512423,0x00b50463,0x123462b7,0xfff28293))
        asm = "li x1,-2048\nli x1,2047\nli x1,-2049\nli x1,2048\nli x1,4096\nli x1,0xffffffff"
        self.assertEqual(words(asm,10), (0x80000093,0x7ff00093,0xfffff0b7,0x7ff08093,
                                         0x000010b7,0x80008093,0x000010b7,0x00008093,
                                         0x000000b7,0xfff08093))

    def test_offsets_and_jal_link(self):
        for value in (-4096,-2048,-2,0,2,2048,4094):
            w, = words(f"beq x6,x7,{value}",1)
            extracted = ((w>>31)<<12) | (((w>>7)&1)<<11) | (((w>>25)&63)<<5) | (((w>>8)&15)<<1)
            self.assertEqual(extracted, value & 0x1fff)
        for value in (-1048576,-2048,-2,0,2,2048,1048574):
            w, = words(f"jal {value}",1)
            extracted = ((w>>31)<<20) | (((w>>12)&255)<<12) | (((w>>20)&1)<<11) | (((w>>21)&1023)<<1)
            self.assertEqual((extracted, w>>7 & 31), (value & 0x1fffff,1))
        self.assertEqual(words("jal a0,4\ncall 4\nret",3), (0x0040056f,0x004000ef,0x00008067))

    def test_la_uses_auipc_pc_on_both_sides(self):
        a = assemble("begin: la t0, far\n.space 2040\nfar: la t1, begin")
        self.assertEqual(struct.unpack_from("<II",a.image), (0x00001297,0x80028293))
        self.assertEqual(struct.unpack_from("<II", a.image,2048), (0x00000317,0x80030313))

    def test_aliases_and_csrs(self):
        pairs = [("mv t0,t1","addi t0,t1,0"), ("nop","addi zero,zero,0"),
                 ("not t0,t1","xori t0,t1,-1"), ("neg t0,t1","sub t0,zero,t1"),
                 ("j 8","jal zero,8"), ("jr s0","jalr x0,(fp)"), ("beqz t0,8","beq t0,x0,8"),
                 ("bnez t0,8","bne t0,x0,8"), ("bltz t0,8","blt t0,x0,8"), ("bgtz t0,8","blt x0,t0,8"),
                 ("bgt a0,a1,8","blt a1,a0,8"), ("ble a0,a1,8","bge a1,a0,8"),
                 ("bgtu a0,a1,8","bltu a1,a0,8"), ("bleu a0,a1,8","bgeu a1,a0,8"),
                 ("csrr a0,mcause","csrrs a0,0x342,x0"), ("csrw mtvec,t0","csrrw x0,0x305,t0"),
                 ("csrs mie,t0","csrrs x0,0x304,t0"),("csrsi mstatus,8","csrrsi x0,0x300,8"),
                 ("csrci mstatus,8","csrrci x0,0x300,8")]
        for pseudo, real in pairs:
            with self.subTest(pseudo=pseudo):
                self.assertEqual(words(pseudo,1), words(real,1))
        for name, number in (("mstatus",0x300),("mie",0x304),("mtvec",0x305),("mscratch",0x340),
                             ("mepc",0x341),("mcause",0x342),("mtval",0x343),("mip",0x344),("mhartid",0xf14)):
            self.assertEqual(words(f"csrr a0,{name}",1)[0]>>20,number)

    def test_mixed_sections_bss_forward_word(self):
        source = """nop
.data
p: .word future, _bss_start, _bss_end, TEXT_START, _stack_top
.bss
.align 5
buf: .space 3
.text
future: li t0,buf
.data
.byte 3
"""
        a = assemble(source)
        self.assertEqual((len(a.image), a.symbols["future"], a.symbols["p"], a.symbols["buf"]),
                         (37, 0x10004, 0x10010, 0x10040))
        self.assertEqual(struct.unpack_from("<5I",a.image,16),(0x10004,0x10030,0x10043,0x10000,0x40000))
        self.assertEqual(a.image[-1], 3)

    def test_absolute_alignment_and_literals(self):
        a = assemble(r"""nop
.data
.ascii "#,\n\t\0\\\""
.byte ',', '#', -128, 255
.asciz "A", "B"
.align 5
.half 0x1234,-2
.bss
.align 4
.space 4096
""")
        self.assertEqual(a.image[16:31], b'#,\n\t\0\\"'+b',#\x80\xffA\0B\0')
        self.assertEqual(a.image[32:],b'\x34\x12\xfe\xff')
        self.assertEqual(a.symbols["_bss_end"],0x11030)
        self.assertTrue(assemble(".data\n.byte 1\n.half 2").warnings)
        self.assertEqual(words(".equ X,(1 << 2) | 1\naddi a0,x0, -'a' + 10\nli t0,(X*8)/4",2),
                         (0xfa900513,0x00a00293))

    def test_dotted_symbols_and_global(self):
        a=assemble(".global .L.a\n.equ K, .L.a\nj .L.a\n.L.a: nop\n.data\n.word K")
        self.assertEqual(a.symbols["K"],0x10004)
        self.assertRegex(a.listing,r"(?m)^\.L\.a\s+00010004\s+T G$")
        self.assertEqual(struct.unpack_from("<I",a.image,16)[0],0x10004)

    def test_diagnostics(self):
        for bad in ["j missing", "again: nop\nagain: nop", ".equ _stack_top,4", ".equ A,B\n.equ B,A",
                    "addi t0,t0,2048","lw t0,-2049(sp)","slli t0,t0,32","csrrwi t0,mie,-1",
                    "csrr t0,0x1000","lui sp,0x100000","li t0,0x100000000",
                    "beq a0,a1,4096","beq a0,a1,-4098","beq a0,a1,3","jal 1048576",
                    "jal -1048578","jal 3","beq a0,a1,far\n.space 4096\nfar: nop",
                    "sw x32,(sp)","add t0,t1","addi t0,,1","fadd.s a0,a1,a2",".section .text",
                    ".bss\n.word 0",".data\naddi t1,t1,1",".data\n.byte 256",".half -32769",
                    ".word 0x100000000",".ascii \"abc",".align -1",".space -1",
                    ".byte 1\nnop","li a0,2/0",".global missing","li a0,__import__('os')"]:
            with self.subTest(bad=bad), self.assertRaises(AsmError):
                assemble(bad)


class CommandLine(unittest.TestCase):
    def test_example_rebuilds(self):
        for number in range(1, 5):
            source = ROOT / "examples" / f"asm_example{number}.s"
            expected = ROOT / "results" / source.stem
            with self.subTest(source=source.name), tempfile.TemporaryDirectory() as directory:
                binary = Path(directory) / "prog.bin"
                command = [sys.executable, ROOT / "assembler.py", source, "-o", binary]
                run = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                for output in (binary, binary.with_suffix(".lst")):
                    self.assertEqual(output.read_bytes(), (expected / output.name).read_bytes())

    def test_default_names_and_failed_build(self):
        with tempfile.TemporaryDirectory() as directory:
            src=Path(directory)/"prog.s"
            command=[sys.executable,ROOT/"assembler.py",src]
            src.write_text("j missing\n")
            run=subprocess.run(command,capture_output=True,text=True)
            self.assertNotEqual(run.returncode,0)
            self.assertIn("prog.s:1: error:",run.stderr)
            self.assertFalse(src.with_suffix(".bin").exists())
            src.write_text("nop\n")
            subprocess.run(command,check=True,capture_output=True)
            old=src.with_suffix(".bin").read_bytes()
            src.write_text("add x32,t1,t2")
            self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0)
            self.assertEqual(src.with_suffix(".bin").read_bytes(),old)
            self.assertNotEqual(subprocess.run(command+["-o",src],capture_output=True).returncode,0)
            self.assertEqual(src.read_text(),"add x32,t1,t2")
