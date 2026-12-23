#!/usr/bin/env python3
"""Writes the nine kernel programs of the study: kernels/{sum,copy,eadd}_u{1,2,4}.asm.

All nine share the same prologue, input generator and output code; only the
region [kernel_begin, kernel_end) changes with the unrolling factor U.
Unrolled loop shape: setup, main loop of U bodies plus one test, scalar cleanup loop.
The array length is read from NVAL at run time, so one program serves every size.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "kernels")

# Registers: $a0 = A, $a1 = B, $a2 = n, C by its label, $v0 = sum, $t0-$t5 temporaries.

BODY = {
    # element bodies used inside a main iteration (offsets are relative to p)
    "sum": {
        "setup_extra": ["    li   $v0, 0"],
        "elem": ["    lw   $t2, {o}($t0)", "    addu $v0, $v0, $t2"],
        "ptr_bump": ["    addiu $t0, $t0, {bump}"],
        "cleanup_elem": ["    lw   $t2, 0($t0)", "    addu $v0, $v0, $t2"],
        "result": "acc",
    },
    "copy": {
        "setup_extra": ["    la   $t6, C"],
        "elem": ["    lw   $t2, {o}($t0)", "    sw   $t2, {o}($t6)"],
        "ptr_bump": ["    addiu $t0, $t0, {bump}", "    addiu $t6, $t6, {bump}"],
        "cleanup_elem": ["    lw   $t2, 0($t0)", "    sw   $t2, 0($t6)"],
        "result": "mem",
    },
    "eadd": {
        "setup_extra": ["    move $t7, $a1",
                        "    la   $t6, C"],
        "elem": ["    lw   $t2, {o}($t0)", "    lw   $t3, {o}($t7)",
                 "    addu $t4, $t2, $t3", "    sw   $t4, {o}($t6)"],
        "ptr_bump": ["    addiu $t0, $t0, {bump}", "    addiu $t7, $t7, {bump}",
                     "    addiu $t6, $t6, {bump}"],
        "cleanup_elem": ["    lw   $t2, 0($t0)", "    lw   $t3, 0($t7)",
                         "    addu $t4, $t2, $t3", "    sw   $t4, 0($t6)"],
        "result": "mem",
    },
}

VERIFY = {
    # summation: the kernel leaves the acc in $v0, print it directly
    "sum": """    move $a0, $v0
    li   $v0, 1
    syscall
    la   $a0, nl
    li   $v0, 4
    syscall
""",
    # copy / eadd: print the checksum of the destination array C
    "copy": """    la   $a0, C
    lw   $a1, NVAL
    jal  checksum
    move $a0, $v0
    li   $v0, 1
    syscall
    la   $a0, nl
    li   $v0, 4
    syscall
""",
}
VERIFY["eadd"] = VERIFY["copy"]

HUMAN = {"sum": "array summation", "copy": "array copy", "eadd": "element-wise addition"}
KNAME = {"sum": "sum_kernel", "copy": "copy_kernel", "eadd": "eadd_kernel"}


def kernel(kind, U):
    """Emit the measured kernel. tools/mips_core.py splits its counts into setup,
    element work, loop control and leftover from the labels emitted here."""
    b = BODY[kind]
    L = []

    def A(text):
        L.append(text)

    def label(name):
        L.append(name + ":")

    label(KNAME[kind])
    label("kernel_begin")
    if U == 1:
        L.append("    # p = A, end = A + 4n")
    else:
        L.append("    # p = A, end = A + 4n, limit = end - %d" % (4 * (U - 1)))
    A("    move $t0, $a0")
    A("    sll  $t1, $a2, 2")
    A("    addu $t1, $a0, $t1")
    for s_ in b["setup_extra"]:
        A(s_)
    if U == 1:
        A("    beq  $t0, $t1, kdone")
        label("main_loop")
        for k_ in b["elem"]:
            A(k_.format(o=0))
        for k_ in b["ptr_bump"]:
            A(k_.format(bump=4))
        A("    bne  $t0, $t1, main_loop")
    else:
        A("    addiu $t5, $t1, %d" % (-4 * (U - 1)))
        A("    beq  $a2, $zero, kdone")
        A("    slt  $t4, $t0, $t5")
        A("    beq  $t4, $zero, cleanup")
        label("main_loop")
        L.append("    # %d elements per iteration" % U)
        for i in range(U):
            for k_ in b["elem"]:
                A(k_.format(o=4 * i))
        for k_ in b["ptr_bump"]:
            A(k_.format(bump=4 * U))
        A("    slt  $t4, $t0, $t5")
        A("    bne  $t4, $zero, main_loop")
        label("cleanup")
        L.append("    # remaining n mod %d elements" % U)
        A("    beq  $t0, $t1, kdone")
        label("cl_loop")
        for k_ in b["cleanup_elem"]:
            A(k_)
        for k_ in b["ptr_bump"]:
            A(k_.format(bump=4))
        A("    bne  $t0, $t1, cl_loop")
    label("kdone")
    label("kernel_end")
    A("    jr   $ra")
    return "\n".join(L)


def program(kind, U):
    body = kernel(kind, U)
    src = r"""# %(name)s.asm - %(human)s, loop unrolled by U = %(U)d
# Measured region: kernel_begin .. kernel_end. Array length: NVAL.
# Expected output for n = 8: %(expects)s

.data
A:      .space 4096
B:      .space 4096
C:      .space 4096
NVAL:   .word 8                  # array length n
RESULT: .word 0
nl:     .asciiz "\n"
spc:    .asciiz " "

.text
.globl main
main:
    # A[i] = 3i + 7, B[i] = 5i + 1
    lw   $s0, NVAL
    la   $s1, A
    la   $s2, B
    li   $t0, 0
    li   $t1, 7
    li   $t2, 1
fill:
    beq  $t0, $s0, fill_done
    sll  $t3, $t0, 2
    addu $t4, $s1, $t3
    sw   $t1, 0($t4)
    addu $t5, $s2, $t3
    sw   $t2, 0($t5)
    addi $t1, $t1, 3
    addi $t2, $t2, 5
    addi $t0, $t0, 1
    j    fill
fill_done:
    move $a0, $s1
    move $a1, $s2
    move $a2, $s0
    jal  %(kname)s

%(store)s
%(verify)s
    # print C when n <= 8
    lw   $t0, NVAL
    li   $t1, 8
    slt  $t2, $t1, $t0
    bne  $t2, $zero, exit
    la   $t3, C
    li   $t4, 0
ploop:
    beq  $t4, $t0, exit
    sll  $t5, $t4, 2
    addu $t5, $t3, $t5
    lw   $a0, 0($t5)
    li   $v0, 1
    syscall
    la   $a0, spc
    li   $v0, 4
    syscall
    addi $t4, $t4, 1
    j    ploop
exit:
    la   $a0, nl
    li   $v0, 4
    syscall
    li   $v0, 10
    syscall

# %(kname)s: $a0 = A, $a1 = B, $a2 = n
%(body)s

# checksum: $a0 = base, $a1 = n -> $v0 = sum of n words
checksum:
    li   $v0, 0
    li   $t0, 0
    beq  $a1, $zero, cs_done
cs_loop:
    sll  $t1, $t0, 2
    addu $t2, $a0, $t1
    lw   $t3, 0($t2)
    addu $v0, $v0, $t3
    addiu $t0, $t0, 1
    bne  $t0, $a1, cs_loop
cs_done:
    jr   $ra
""" % {
        "name": "%s_u%d" % (kind, U),
        "human": HUMAN[kind],
        "U": U,
        "kname": KNAME[kind],
        "body": body,
        "store": ("    la   $t0, C\n    sw   $v0, 0($t0)\n    move $s3, $v0"
                  if kind == "sum" else
                  "    la   $t0, C\n    lw   $s3, 0($t0)"),
        "verify": VERIFY[kind],
        "expects": {"sum": "140", "copy": "140", "eadd": "288"}[kind],
    }
    return src


def main():
    os.makedirs(OUT, exist_ok=True)
    files = []
    for kind in ("sum", "copy", "eadd"):
        for U in (1, 2, 4):
            p = os.path.join(OUT, "%s_u%d.asm" % (kind, U))
            with open(p, "w") as f:
                f.write(program(kind, U))
            files.append(p)
    print("wrote %d programs to %s" % (len(files), OUT))


if __name__ == "__main__":
    main()
