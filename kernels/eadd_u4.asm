# eadd_u4.asm - element-wise addition, loop unrolled by U = 4
# Measured region: kernel_begin .. kernel_end. Array length: NVAL.
# Expected output for n = 8: 288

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
    jal  eadd_kernel

    la   $t0, C
    lw   $s3, 0($t0)
    la   $a0, C
    lw   $a1, NVAL
    jal  checksum
    move $a0, $v0
    li   $v0, 1
    syscall
    la   $a0, nl
    li   $v0, 4
    syscall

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

# eadd_kernel: $a0 = A, $a1 = B, $a2 = n
eadd_kernel:
kernel_begin:
    # p = A, end = A + 4n, limit = end - 12
    move $t0, $a0
    sll  $t1, $a2, 2
    addu $t1, $a0, $t1
    move $t7, $a1
    la   $t6, C
    addiu $t5, $t1, -12
    beq  $a2, $zero, kdone
    slt  $t4, $t0, $t5
    beq  $t4, $zero, cleanup
main_loop:
    # 4 elements per iteration
    lw   $t2, 0($t0)
    lw   $t3, 0($t7)
    addu $t4, $t2, $t3
    sw   $t4, 0($t6)
    lw   $t2, 4($t0)
    lw   $t3, 4($t7)
    addu $t4, $t2, $t3
    sw   $t4, 4($t6)
    lw   $t2, 8($t0)
    lw   $t3, 8($t7)
    addu $t4, $t2, $t3
    sw   $t4, 8($t6)
    lw   $t2, 12($t0)
    lw   $t3, 12($t7)
    addu $t4, $t2, $t3
    sw   $t4, 12($t6)
    addiu $t0, $t0, 16
    addiu $t7, $t7, 16
    addiu $t6, $t6, 16
    slt  $t4, $t0, $t5
    bne  $t4, $zero, main_loop
cleanup:
    # remaining n mod 4 elements
    beq  $t0, $t1, kdone
cl_loop:
    lw   $t2, 0($t0)
    lw   $t3, 0($t7)
    addu $t4, $t2, $t3
    sw   $t4, 0($t6)
    addiu $t0, $t0, 4
    addiu $t7, $t7, 4
    addiu $t6, $t6, 4
    bne  $t0, $t1, cl_loop
kdone:
kernel_end:
    jr   $ra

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
