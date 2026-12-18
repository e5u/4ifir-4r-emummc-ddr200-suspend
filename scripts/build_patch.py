import hashlib, struct
from pathlib import Path
from keystone.keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN

import argparse

EXPECTED_ORIG = 'f8b32bf51271fa58263599e965ec13794f0675b4a76d2c429f818e03cde9e931'
EXPECTED_OUT = '4c02e68b90fc494e795c364d319f335e3c9e82b45ef3c63b294e0416e305f5e1'

_ap = argparse.ArgumentParser(description='Build the 4IFIR 4R DDR200-awake / SDR104-sleep emummc.kipm patch.')
_ap.add_argument('input', help='original 4IFIR 4R emummc.kipm (flat image after 0x80-byte KIPM caps header)')
_ap.add_argument('output', nargs='?', default='emummc_ddr200.kipm', help='output path')
_ap.add_argument('--allow-different-base', action='store_true', help='allow a base file whose SHA-256 differs from the tested 4R build')
_args = _ap.parse_args()
src = Path(_args.input)
dst = Path(_args.output)
_src_hash = hashlib.sha256(src.read_bytes()).hexdigest()
if _src_hash != EXPECTED_ORIG and not _args.allow_different_base:
    raise SystemExit(f'unexpected base SHA-256 {_src_hash}; tested base is {EXPECTED_ORIG} (use --allow-different-base at your own risk)')
ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
cs = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)

CMD6 = 0x26140
SET_SDR = 0x26240
RESTORE = 0x263c0
CLOSE = 0x26600
ENSURE = 0x26680
OPEN = 0x26900
SKIP_RESET = 0x26800

funcs = {}
funcs[CMD6] = r"""
    stp x29, x30, [sp, #-0x80]!
    mov x29, sp
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    mov x19, x0
    mov x20, x1
    mov w21, w2
    add x0, sp, #0x38
    mov w1, #6
    mov w2, w21
    mov w3, #1
    mov w4, #0
    bl 0x4db0
    str xzr, [sp, #0x60]
    str wzr, [sp, #0x68]
    mov x0, #0x40
    movk x0, #1, lsl #32
    stp x20, x0, [sp, #0x50]
    add x1, sp, #0x38
    add x2, sp, #0x50
    mov x3, #0
    ldr x0, [x19]
    bl 0x6430
    cbz w0, cmd6_fail
    ldr x0, [x19]
    add x1, sp, #0x30
    mov w2, #4
    mov w3, #1
    str wzr, [sp, #0x30]
    bl 0x4af0
    ldr w1, [sp, #0x30]
    mov w0, #0xa080
    movk w0, #0xfdf9, lsl #16
    tst w1, w0
    cset w0, eq
    b cmd6_done
cmd6_fail:
    mov w0, #0
cmd6_done:
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x29, x30, [sp], #0x80
    ret
"""

funcs[SET_SDR] = r"""
    stp x29, x30, [sp, #-0x60]!
    mov x29, sp
    stp x19, x20, [sp, #0x10]
    mov x19, x0
    ldr x0, [x19]
    str wzr, [x0, #0x5c]

    mov x0, x19
    add x1, sp, #0x20
    bl 0x1c80
    cbz w0, sdr_try_step

    mov x0, x19
    add x1, sp, #0x20
    mov w2, #0xff03
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, sdr_try_step
    ldrb w0, [sp, #0x30]
    cmp w0, #3
    b.eq sdr_mode_ok

sdr_try_step:
    mov x0, x19
    add x1, sp, #0x20
    bl 0x1c80
    cbz w0, sdr_fail
    mov x0, x19
    add x1, sp, #0x20
    mov w2, #0xff00
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, sdr_fail
    ldrb w0, [sp, #0x30]
    cbnz w0, sdr_fail
    ldr x0, [x19]
    mov w1, #8
    bl 0x50c0
    cbz w0, sdr_fail
    mov x0, x19
    add x1, sp, #0x20
    bl 0x1c80
    cbz w0, sdr_fail
    mov x0, x19
    add x1, sp, #0x20
    mov w2, #0xfff3
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, sdr_fail
    ldrb w0, [sp, #0x30]
    and w0, w0, #0xf
    cmp w0, #3
    b.ne sdr_fail

sdr_mode_ok:
    ldr x0, [x19]
    mov w1, #11
    bl 0x50c0
    cbz w0, sdr_to_sdr12
    ldr x0, [x19]
    mov w1, #11
    mov w2, #0x13
    bl 0x5930
    cbz w0, sdr_to_sdr12
    mov x0, x19
    add x1, sp, #0x20
    bl 0x1c80
    cbz w0, sdr_to_sdr12
    mov w1, #104
    strh w1, [x19, #0x82]
    mov w0, #1
    b sdr_done

sdr_to_sdr12:
    mov x0, x19
    add x1, sp, #0x20
    mov w2, #0xff00
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, sdr_fail
    ldrb w0, [sp, #0x30]
    cbnz w0, sdr_fail
    ldr x0, [x19]
    mov w1, #8
    bl 0x50c0
    cbz w0, sdr_fail
    mov x0, x19
    add x1, sp, #0x20
    bl 0x1c80
    cbz w0, sdr_fail
    mov w1, #12
    strh w1, [x19, #0x82]
    mov w0, #1
    b sdr_done

sdr_fail:
    mov w0, #0
sdr_done:
    ldp x19, x20, [sp, #0x10]
    ldp x29, x30, [sp], #0x60
    ret
"""

funcs[RESTORE] = r"""
    stp x29, x30, [sp, #-0x80]!
    mov x29, sp
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    mov x19, x0
    ldr x0, [x19]
    mov w1, #0
    bl 0x54b0

    mov x0, x19
    add x1, sp, #0x30
    bl 0x1c80
    cbz w0, ddr_fail
    ldr x0, [x19]
    mov w1, #8
    bl 0x50c0
    cbz w0, ddr_fail

    mov x0, x19
    add x1, sp, #0x30
    mov w2, #0xfff0
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, ddr_fail
    ldrb w0, [sp, #0x40]
    cbnz w0, ddr_fail

    mov x0, x19
    add x1, sp, #0x30
    mov w2, #0
    mov w3, #1
    mov w4, #14
    bl 0x2d40
    cbz w0, ddr_fail
    ldrb w0, [sp, #0x40]
    cmp w0, #0xe0
    b.ne ddr_fail
    ldrb w0, [sp, #0x30]
    ldrb w1, [sp, #0x31]
    lsl w0, w0, #8
    orr w0, w0, w1
    cmp w0, #800
    b.hi ddr_fail

    mov x0, x19
    add x1, sp, #0x30
    mov w2, #0xffef
    movk w2, #0x80ff, lsl #16
    bl CMD6_ADDR
    cbz w0, ddr_fail
    ldrb w0, [sp, #0x40]
    cmp w0, #0xe0
    b.ne ddr_fail

    ldr x0, [x19]
    mov w1, #15
    bl 0x50c0
    cbz w0, ddr_fail
    ldr x0, [x19]
    mov w1, #15
    mov w2, #0x13
    bl 0x5930
    cbz w0, ddr_fail
    mov x0, x19
    add x1, sp, #0x30
    bl 0x1c80
    cbz w0, ddr_fail

    ldr x20, [x19]
    mov x0, x20
    bl 0x4b70
    mov w21, w0

    mov x0, x20
    mov w1, #11
    bl 0x50c0
    cbz w0, ddr_fail
    mov x0, x20
    mov w1, w21
    mov w2, #0
    bl 0x5590
    mov x0, x19
    add x1, sp, #0x30
    bl 0x1c80
    mov w22, w0

    mov x0, x20
    mov w1, #15
    bl 0x50c0
    cbz w0, ddr_fail
    mov x0, x20
    mov w1, w21
    mov w2, #1
    bl 0x5590
    cbz w22, ddr_fail
    mov x0, x19
    add x1, sp, #0x30
    bl 0x1c80
    cbz w0, ddr_fail

    mov x0, x19
    add x1, sp, #0x30
    bl 0x2cb0
    cbz w0, ddr_fail

    ldr x20, [x19]
    mov x0, x20
    mov w1, #1
    bl 0x54b0
    mov w1, #1
    str w1, [x19, #0xa8]
    mov w1, #200
    strh w1, [x19, #0x82]
    mov w0, #1
    b ddr_done

ddr_fail:
    mov x0, x19
    bl SET_SDR_ADDR
    mov w0, #0
ddr_done:
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x29, x30, [sp], #0x80
    ret
"""

funcs[CLOSE] = r"""
    stp x29, x30, [sp, #-0x30]!
    mov x29, sp
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    adrp x0, #0x33000
    ldr x21, [x0, #0x20]
    cbz x21, close_after
    ldrh w1, [x21, #0x82]
    cmp w1, #200
    b.ne close_check104
    adrp x0, #0x45000
    strb wzr, [x0, #0x2a4]
    mov x0, x21
    bl SET_SDR_ADDR
    cbz w0, close_after
    adrp x0, #0x45000
    mov w1, #1
    strb w1, [x0, #0x2a4]
    b close_after
close_check104:
    cmp w1, #104
    b.ne close_after
    adrp x0, #0x45000
    mov w1, #1
    strb w1, [x0, #0x2a4]
close_after:
    mov w0, #0
    bl 0x4aa0
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x29, x30, [sp], #0x30
    b 0x9080
"""

funcs[SKIP_RESET] = r"""
    adrp x1, #0x33000
    ldr x1, [x1, #0x20]
    cbz x1, reset_orig
    ldrh w1, [x1, #0x82]
    cmp w1, #200
    b.eq reset_orig
    b 0x8e08
reset_orig:
    bl 0x4dc0
    b 0x8e08
"""

funcs[ENSURE] = r"""
    stp x29, x30, [sp, #-0x40]!
    mov x29, sp
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    mov x19, x0
    ldrh w1, [x19, #0x82]
    cmp w1, #200
    b.ne ensure_non200
    ldr x20, [x19]
    mov x0, x20
    mov w1, #15
    bl 0x50c0
    cbz w0, ensure_fallback
    mov x0, x19
    bl SET_SDR_ADDR
    cbz w0, ensure_fallback
    adrp x0, #0x45000
    mov w1, #1
    strb w1, [x0, #0x2a4]
    b ensure_ok
ensure_fallback:
    mov x0, x20
    mov w1, #15
    bl 0x50c0
    mov x0, x20
    bl 0x58c0
    mov x0, x20
    mov w1, #1
    bl 0x54b0
    mov w1, #1
    str w1, [x19, #0xa8]
    adrp x0, #0x45000
    strb wzr, [x0, #0x2a4]
    b ensure_ok
ensure_non200:
    cmp w1, #104
    b.eq ensure_flag
    cmp w1, #12
    b.eq ensure_flag
    b ensure_ok
ensure_flag:
    adrp x0, #0x45000
    mov w1, #1
    strb w1, [x0, #0x2a4]
ensure_ok:
    mov w0, #1
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x29, x30, [sp], #0x40
    ret
"""

funcs[OPEN] = r"""
    stp x29, x30, [sp, #-0x90]!
    mov x29, sp
    stp x19, x21, [sp, #0x10]
    stp x22, x23, [sp, #0x20]
    mov w20, w0
    cbnz w20, open_skip
    adrp x0, #0x45000
    ldrb w1, [x0, #0x2a4]
    cbz w1, open_skip
    adrp x0, #0x33000
    ldr x21, [x0, #0x20]
    cbz x21, open_skip
    ldrh w1, [x21, #0x82]
    cmp w1, #200
    b.eq open_clear
    ldr x0, [x21]
    str wzr, [x0, #0x5c]
    mov x0, x21
    mov w1, #0
    bl 0x54b0
    mov x0, x21
    mov w1, #15
    add x2, sp, #0x30
    bl 0x2f10
    mov w22, w0
    ldr x0, [x21]
    mov w1, #1
    bl 0x54b0
    cbz w22, open_clear
    mov w1, #1
    str w1, [x21, #0xa8]
open_clear:
    adrp x1, #0x45000
    strb wzr, [x1, #0x2a4]
open_skip:
    ldp x19, x21, [sp, #0x10]
    ldp x22, x23, [sp, #0x20]
    ldp x29, x30, [sp], #0x90
    b 0x8f74
"""

funcs = {a: asm.replace('CMD6_ADDR', hex(CMD6)).replace('SET_SDR_ADDR', hex(SET_SDR)).replace('RESTORE_ADDR', hex(RESTORE)) for a,asm in funcs.items()}

b = bytearray(src.read_bytes())
assert len(b) == 1073280
assert b[0x80+0x26124:0x80+0x27004] == b'\x00'*(0x27004-0x26124)

def branch_word(site, target):
    enc, _ = ks.asm(f'b {hex(target)}', addr=site)
    return struct.unpack('<I', bytes(enc))[0]

def patch_word(va, word):
    off = va + 0x80
    b[off:off+4] = struct.pack('<I', word)

patch_word(0x8f70, branch_word(0x8f70, OPEN))
patch_word(0x9078, branch_word(0x9078, CLOSE))
patch_word(0x8b74, branch_word(0x8b74, ENSURE))
patch_word(0x8e04, branch_word(0x8e04, SKIP_RESET))

b[0x80+0x26124:0x80+0x27004] = b'\x00'*(0x27004-0x26124)
addrs = sorted(funcs)
for idx, addr in enumerate(addrs):
    nxt = addrs[idx+1] if idx+1 < len(addrs) else 0x27004
    enc, _ = ks.asm(funcs[addr], addr=addr)
    data = bytes(enc)
    print(f'{addr:#x}: {len(data)} bytes -> {addr+len(data):#x} (limit {nxt:#x})')
    assert addr + len(data) <= nxt, f'overflow {addr:#x}'
    off = 0x80 + addr
    b[off:off+len(data)] = data

dst.write_bytes(b)
print('written', dst, len(b), hashlib.sha256(b).hexdigest())
print('branch open', b[0x80+0x8f70:0x80+0x8f74].hex())
print('branch close', b[0x80+0x9078:0x80+0x907c].hex())
print('branch ensure', b[0x80+0x8b74:0x80+0x8b78].hex())
print('branch reset', b[0x80+0x8e04:0x80+0x8e08].hex())
for addr in addrs:
    print(f'===== {addr:#x} =====')
    enc, _ = ks.asm(funcs[addr], addr=addr)
    for ins in cs.disasm(bytes(enc), addr):
        print(f'{ins.address:06x}: {ins.bytes.hex():8s} {ins.mnemonic:8s} {ins.op_str}')


