# Each instruction is followed by its expected machine word.
.globl _start
.text
_start:
    add a0, t0, t6          # 0x01f28533
    sub a0, t0, t6          # 0x41f28533
    sll a0, t0, t6          # 0x01f29533
    slt a0, t0, t6          # 0x01f2a533
    sltu a0, t0, t6         # 0x01f2b533
    xor a0, t0, t6          # 0x01f2c533
    srl a0, t0, t6          # 0x01f2d533
    sra a0, t0, t6          # 0x41f2d533
    or a0, t0, t6           # 0x01f2e533
    and a0, t0, t6          # 0x01f2f533
    mul a0, t0, t6          # 0x03f28533
    mulh a0, t0, t6         # 0x03f29533
    mulhsu a0, t0, t6       # 0x03f2a533
    mulhu a0, t0, t6        # 0x03f2b533
    div a0, t0, t6          # 0x03f2c533
    divu a0, t0, t6         # 0x03f2d533
    rem a0, t0, t6          # 0x03f2e533
    remu a0, t0, t6         # 0x03f2f533
    addi a0, t0, -2048      # 0x80028513
    slti a0, t0, -9         # 0xff72a513
    sltiu a0, t0, -2048     # 0x8002b513
    xori a0, t0, -1         # 0xfff2c513
    ori a0, t0, 2047        # 0x7ff2e513
    andi a0, t0, 0          # 0x0002f513
    slli a0, t0, 31         # 0x01f29513
    srli a0, t0, 31         # 0x01f2d513
    srai a0, t0, 31         # 0x41f2d513
    lb a0, -2048(t0)        # 0x80028503
    lh a0, -2(t0)           # 0xffe29503
    lw a0, 2044(t0)         # 0x7fc2a503
    lbu a0, 2047(t0)        # 0x7ff2c503
    lhu a0, (t0)            # 0x0002d503
    jalr ra, 0(t3)          # 0x000e00e7
    sb a0, -2048(t0)        # 0x80a28023
    sh a0, -2(t0)           # 0xfea29f23
    sw a0, 2044(t0)         # 0x7ea2ae23
    beq a0, t6, target      # 0x05f50663
    bne a0, t6, _start      # 0xf7f516e3
    blt a0, t6, target      # 0x05f54263
    bge a0, t6, _start      # 0xf7f552e3
    bltu a0, t6, target     # 0x03f56e63
    bgeu a0, t6, _start     # 0xf5f57ee3
    lui a1, 0xabcde         # 0xabcde5b7
    auipc a1, 0x54321       # 0x54321597
    jal ra, _start          # 0xf51ff0ef
    ecall                   # 0x00000073
    ebreak                  # 0x00100073
    fence                   # 0x0ff0000f
    csrrw t4, mtvec, a5     # 0x30579ef3
    csrrs t4, mie, a5       # 0x3047aef3
    csrrc t4, mstatus, a5   # 0x3007bef3
    csrrwi t4, mscratch, 31 # 0x340fdef3
    csrrsi t4, mepc, 8      # 0x34146ef3
    csrrci t4, 0x7c0, 3     # 0x7c01fef3
    mret                    # 0x30200073
target:
    wfi                     # 0x10500073
