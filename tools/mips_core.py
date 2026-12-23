"""Independent MIPS assembler and interpreter used as the project's counting harness.

It is written from the MIPS ISA and the MARS 4.5 pseudo-instruction table, and it does
not call MARS or read any saved result. It covers the instructions our programs use and
expands pseudo-instructions (li, la, move, blt, lw/sw/lb/sb with a label) exactly as
MARS does, so word counts, addresses and machine code match MARS.

    prog = assemble_file("kernels/sum_u4.asm").link()
    mach = Machine(prog).run()
    mach.steps         # executed instructions, whole program
    mach.kernel_steps  # executed instructions in [kernel_begin, kernel_end)
    mach.role_steps    # executed instructions per role (setup, elem, cntl, cln, clnctl)
    mach.stdout        # what the program printed

Memory layout is the MARS default: .text at 0x00400000, .data at 0x10010000,
$sp = 0x7fffeffc, $gp = 0x10008000.
"""
import re
import struct

TEXT_BASE = 0x00400000
DATA_BASE = 0x10010000
STACK_TOP = 0x7FFFEFFC
GP_INIT = 0x10008000
MAX_STEPS = 50_000_000

REGS = ("zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 "
        "s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra").split()
REG = {name: i for i, name in enumerate(REGS)}

R_FUNCT = {"add": 0x20, "addu": 0x21, "sub": 0x22, "subu": 0x23, "and": 0x24,
           "or": 0x25, "xor": 0x26, "nor": 0x27, "slt": 0x2A, "sltu": 0x2B}
SHIFT_FUNCT = {"sll": 0x00, "srl": 0x02, "sra": 0x03}
I_OPCODE = {"addi": 0x08, "addiu": 0x09, "slti": 0x0A, "andi": 0x0C, "ori": 0x0D,
            "xori": 0x0E}
MEM_OPCODE = {"lb": 0x20, "lw": 0x23, "lbu": 0x24, "sb": 0x28, "sw": 0x2B}
BRANCH_OPCODE = {"beq": 0x04, "bne": 0x05}


class AsmError(Exception):
    pass


def u32(v):
    return v & 0xFFFFFFFF


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def reg(tok):
    tok = tok.strip()
    if not tok.startswith("$"):
        raise AsmError("register expected: %r" % tok)
    name = tok[1:]
    return int(name) if name.isdigit() else REG[name]


def imm(tok):
    return int(tok.strip(), 0)


def is_imm(tok):
    try:
        imm(tok)
        return True
    except ValueError:
        return False


def split_args(text):
    return [a.strip() for a in text.split(",")] if text.strip() else []


def strip_comment(line):
    """Return (code, comment) with '#' inside string literals left alone."""
    in_str = False
    for i, ch in enumerate(line):
        if ch == '"' and (i == 0 or line[i - 1] != "\\"):
            in_str = not in_str
        elif ch == "#" and not in_str:
            return line[:i], line[i + 1:]
    return line, ""


def hi_adj(addr):
    """Upper half for 'lui' when the lower half is used as a signed offset."""
    return ((addr >> 16) + (1 if addr & 0x8000 else 0)) & 0xFFFF


class Program:
    """Result of assembly. ops[i] is the machine instruction at TEXT_BASE + 4*i."""

    def __init__(self, name):
        self.name = name
        self.ops = []
        self.labels = {}
        self.data = bytearray()
        self._data_fixups = []
        self.linked = False

    # ---------------------------------------------------------------- queries
    @property
    def text_words(self):
        return len(self.ops)

    def index_of(self, label):
        return (self.labels[label] - TEXT_BASE) // 4

    def kernel_range(self):
        """Word indices [k0, k1) of the measured region."""
        return self.index_of("kernel_begin"), self.index_of("kernel_end")

    def role_sizes(self):
        k0, k1 = self.kernel_range()
        sizes = {}
        for op in self.ops[k0:k1]:
            if op["role"]:
                sizes[op["role"]] = sizes.get(op["role"], 0) + 1
        return sizes

    def words(self):
        return [op["word"] for op in self.ops]

    # ------------------------------------------------------------------- link
    def link(self):
        """Resolve labels, then encode every instruction into its 32-bit word."""
        if self.linked:
            return self
        for addr, sym in self._data_fixups:
            self.data[addr - DATA_BASE:addr - DATA_BASE + 4] = struct.pack("<I", self.value(sym))
        for i, op in enumerate(self.ops):
            op["pc"] = TEXT_BASE + 4 * i
            op["word"] = encode(op, self)
        self.linked = True
        return self

    def value(self, tok):
        tok = tok.strip()
        if is_imm(tok):
            return imm(tok)
        if tok not in self.labels:
            raise AsmError("%s: undefined label %r" % (self.name, tok))
        return self.labels[tok]


# ---------------------------------------------------------------- assembler
# Roles come from the kernel's labels: everything from kernel_begin to main_loop is
# setup; in main_loop the pointer bumps and the loop test are loop control and the
# rest is element work; cleanup/cl_loop is the leftover loop, split the same way.
SECTION = {"kernel_begin": "setup", "main_loop": "loop", "cleanup": "cleanup",
           "cl_loop": "cl_loop", "kdone": "exit", "kernel_end": "exit"}
CONTROL = ("addiu", "slt", "bne")


def role_of(section, mnem):
    if section == "loop":
        return "cntl" if mnem in CONTROL else "elem"
    if section == "cl_loop":
        return "clnctl" if mnem in CONTROL else "cln"
    return {"setup": "setup", "cleanup": "cln", "exit": "exit"}.get(section)


def assemble_file(path):
    with open(path) as f:
        return assemble_source(f.read(), name=path)


def assemble_source(src, name="<source>"):
    prog = Program(name)
    # pass 1 sizes every statement so that labels get their addresses
    stmts = []
    segment = "text"
    section = None
    text_words = 0
    dp = DATA_BASE
    for lineno, raw in enumerate(src.splitlines(), 1):
        code, _ = strip_comment(raw)
        code = code.strip()
        while True:
            m = re.match(r"^([A-Za-z_.$][\w.$]*)\s*:\s*(.*)$", code)
            if not m:
                break
            label, code = m.group(1), m.group(2).strip()
            if segment == "data":
                if code.startswith(".word") and dp % 4:
                    dp += 4 - dp % 4
                prog.labels[label] = dp
            else:
                prog.labels[label] = TEXT_BASE + 4 * text_words
                section = SECTION.get(label)
        if not code:
            continue
        mnem, _, rest = code.partition(" ")
        mnem = mnem.strip()
        rest = rest.strip()
        if mnem == ".data":
            segment = "data"
        elif mnem == ".text":
            segment = "text"
        elif mnem in (".globl", ".global", ".extern"):
            pass
        elif segment == "data":
            dp = data_directive(prog, mnem, rest, dp)
        else:
            stmts.append((lineno, mnem, split_args(rest), role_of(section, mnem), code))
            text_words += len(expand(mnem, split_args(rest), None))
    # pass 2 expands with label values known
    for lineno, mnem, args, role, code in stmts:
        for op, oargs in expand(mnem, args, prog):
            prog.ops.append(dict(op=op, args=oargs, role=role, line=lineno, src=code))
    return prog


def data_directive(prog, mnem, rest, dp):
    def put(addr, blob):
        end = addr - DATA_BASE + len(blob)
        if len(prog.data) < end:
            prog.data.extend(bytes(end - len(prog.data)))
        prog.data[addr - DATA_BASE:end] = blob

    if mnem == ".word":
        if dp % 4:
            dp += 4 - dp % 4
        for item in split_args(rest):
            if ":" in item:                       # value:count
                val, count = item.split(":")
                items = [val] * int(count)
            else:
                items = [item]
            for v in items:
                put(dp, b"\0\0\0\0")
                if is_imm(v):
                    put(dp, struct.pack("<I", u32(imm(v))))
                else:
                    prog._data_fixups.append((dp, v))
                dp += 4
    elif mnem == ".space":
        size = imm(rest)
        put(dp, bytes(size))
        dp += size
    elif mnem in (".ascii", ".asciiz"):
        body = rest[rest.index('"') + 1:rest.rindex('"')]
        blob = body.encode("latin1").decode("unicode_escape").encode("latin1")
        if mnem == ".asciiz":
            blob += b"\0"
        put(dp, blob)
        dp += len(blob)
    elif mnem == ".byte":
        for v in split_args(rest):
            put(dp, bytes([imm(v) & 0xFF]))
            dp += 1
    elif mnem == ".align":
        a = 1 << imm(rest)
        dp = (dp + a - 1) // a * a
    else:
        raise AsmError("unsupported data directive %s" % mnem)
    return dp


MEM_ARG = re.compile(r"^(-?[\w]*)\s*\(\s*(\$\w+)\s*\)$")


def expand(mnem, args, prog):
    """Expand one source statement into machine instructions (MARS 4.5 rules).

    With prog=None only the number of instructions matters (pass 1)."""
    val = (lambda t: prog.value(t)) if prog else (lambda t: 0)
    if mnem == "move":
        return [("addu", [args[0], "$zero", args[1]])]
    if mnem == "li":
        v = imm(args[1])
        if -32768 <= v <= 32767:
            return [("addiu", [args[0], "$zero", str(v)])]
        if 0 <= v <= 0xFFFF:
            return [("ori", [args[0], "$zero", str(v)])]
        v = u32(v)
        return [("lui", ["$at", str(v >> 16)]), ("ori", [args[0], "$at", str(v & 0xFFFF)])]
    if mnem == "la":
        a = val(args[1])
        return [("lui", ["$at", str(a >> 16)]), ("ori", [args[0], "$at", str(a & 0xFFFF)])]
    if mnem in MEM_OPCODE:
        m = MEM_ARG.match(args[1])
        if m:
            return [(mnem, [args[0], m.group(1) or "0", m.group(2)])]
        if args[1].startswith("($"):
            return [(mnem, [args[0], "0", args[1][1:-1]])]
        a = val(args[1])                          # plain label
        lo = a & 0xFFFF
        lo = lo - 0x10000 if lo & 0x8000 else lo
        return [("lui", ["$at", str(hi_adj(a))]), (mnem, [args[0], str(lo), "$at"])]
    if mnem == "blt":
        return [("slt", ["$at", args[0], args[1]]), ("bne", ["$at", "$zero", args[2]])]
    if mnem in ("addi", "addiu") and not (-32768 <= imm(args[2]) <= 32767):
        raise AsmError("32-bit immediate in %s is not supported" % mnem)
    if mnem in BRANCH_OPCODE and not args[1].startswith("$"):
        raise AsmError("branch with an immediate operand is not supported")
    return [(mnem, list(args))]


def encode(op, prog):
    o, a = op["op"], op["args"]
    pc = op["pc"]
    if o in R_FUNCT:
        return (reg(a[1]) << 21) | (reg(a[2]) << 16) | (reg(a[0]) << 11) | R_FUNCT[o]
    if o in SHIFT_FUNCT:
        return (reg(a[1]) << 16) | (reg(a[0]) << 11) | ((imm(a[2]) & 31) << 6) | SHIFT_FUNCT[o]
    if o == "mul":
        return (0x1C << 26) | (reg(a[1]) << 21) | (reg(a[2]) << 16) | (reg(a[0]) << 11) | 0x02
    if o == "jr":
        return (reg(a[0]) << 21) | 0x08
    if o == "syscall":
        return 0x0000000C
    if o in I_OPCODE:
        return (I_OPCODE[o] << 26) | (reg(a[1]) << 21) | (reg(a[0]) << 16) | (imm(a[2]) & 0xFFFF)
    if o == "lui":
        return (0x0F << 26) | (reg(a[0]) << 16) | (imm(a[1]) & 0xFFFF)
    if o in MEM_OPCODE:
        return (MEM_OPCODE[o] << 26) | (reg(a[2]) << 21) | (reg(a[0]) << 16) | (imm(a[1]) & 0xFFFF)
    if o in BRANCH_OPCODE:
        off = (prog.value(a[2]) - (pc + 4)) >> 2
        return (BRANCH_OPCODE[o] << 26) | (reg(a[0]) << 21) | (reg(a[1]) << 16) | (off & 0xFFFF)
    if o in ("j", "jal"):
        return ((0x02 if o == "j" else 0x03) << 26) | ((prog.value(a[0]) >> 2) & 0x3FFFFFF)
    raise AsmError("%s: unsupported instruction %r" % (prog.name, o))


# -------------------------------------------------------------- interpreter
class Machine:
    """Executes a linked Program and counts every executed instruction."""

    def __init__(self, prog, trace=False):
        if not prog.linked:
            prog.link()
        self.prog = prog
        self.trace = trace
        self.r = [0] * 32
        self.r[REG["sp"]] = STACK_TOP
        self.r[REG["gp"]] = GP_INIT
        self.data = bytearray(prog.data) + bytearray(0x40000)
        self.stack = bytearray(0x100000)          # 0x7FF00000 .. 0x7FFFFFFF
        self.steps = 0
        self.kernel_steps = 0
        self.role_steps = {}
        self.hot = {}
        self.stdout = ""

    # memory
    def _seg(self, addr, n):
        if DATA_BASE <= addr and addr + n <= DATA_BASE + len(self.data):
            return self.data, addr - DATA_BASE
        if 0x7FF00000 <= addr and addr + n <= 0x80000000:
            return self.stack, addr - 0x7FF00000
        raise AsmError("address out of range: 0x%08x" % addr)

    def load(self, addr, n):
        if n == 4 and addr % 4:
            raise AsmError("unaligned word load at 0x%08x" % addr)
        mem, off = self._seg(addr, n)
        return bytes(mem[off:off + n])

    def store(self, addr, blob):
        if len(blob) == 4 and addr % 4:
            raise AsmError("unaligned word store at 0x%08x" % addr)
        mem, off = self._seg(addr, len(blob))
        mem[off:off + len(blob)] = blob

    def run(self):
        prog, r = self.prog, self.r
        ops = prog.ops
        try:
            k0, k1 = prog.kernel_range()
        except KeyError:
            k0 = k1 = -1
        pc = prog.labels.get("main", TEXT_BASE)
        out = []
        while True:
            i = (pc - TEXT_BASE) >> 2
            if not 0 <= i < len(ops):
                break                              # fell off the end of .text
            op = ops[i]
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise AsmError("step limit reached")
            if k0 <= i < k1:
                self.kernel_steps += 1
            if op["role"]:
                self.role_steps[op["role"]] = self.role_steps.get(op["role"], 0) + 1
            if self.trace:
                self.hot[i] = self.hot.get(i, 0) + 1
            o, a = op["op"], op["args"]
            npc = pc + 4

            def wr(dst, v):
                k = reg(dst)
                if k:
                    r[k] = u32(v)

            if o in ("addu", "add"):
                wr(a[0], r[reg(a[1])] + r[reg(a[2])])
            elif o in ("subu", "sub"):
                wr(a[0], r[reg(a[1])] - r[reg(a[2])])
            elif o in ("addiu", "addi"):
                wr(a[0], r[reg(a[1])] + imm(a[2]))
            elif o == "ori":
                wr(a[0], r[reg(a[1])] | (imm(a[2]) & 0xFFFF))
            elif o == "andi":
                wr(a[0], r[reg(a[1])] & (imm(a[2]) & 0xFFFF))
            elif o == "xori":
                wr(a[0], r[reg(a[1])] ^ (imm(a[2]) & 0xFFFF))
            elif o == "lui":
                wr(a[0], (imm(a[1]) & 0xFFFF) << 16)
            elif o == "and":
                wr(a[0], r[reg(a[1])] & r[reg(a[2])])
            elif o == "or":
                wr(a[0], r[reg(a[1])] | r[reg(a[2])])
            elif o == "xor":
                wr(a[0], r[reg(a[1])] ^ r[reg(a[2])])
            elif o == "nor":
                wr(a[0], ~(r[reg(a[1])] | r[reg(a[2])]))
            elif o == "slt":
                wr(a[0], int(s32(r[reg(a[1])]) < s32(r[reg(a[2])])))
            elif o == "sltu":
                wr(a[0], int(r[reg(a[1])] < r[reg(a[2])]))
            elif o == "slti":
                wr(a[0], int(s32(r[reg(a[1])]) < imm(a[2])))
            elif o == "sll":
                wr(a[0], r[reg(a[1])] << imm(a[2]))
            elif o == "srl":
                wr(a[0], r[reg(a[1])] >> imm(a[2]))
            elif o == "sra":
                wr(a[0], s32(r[reg(a[1])]) >> imm(a[2]))
            elif o == "mul":
                wr(a[0], s32(r[reg(a[1])]) * s32(r[reg(a[2])]))
            elif o in MEM_OPCODE:
                addr = u32(r[reg(a[2])] + imm(a[1]))
                if o == "lw":
                    wr(a[0], struct.unpack("<I", self.load(addr, 4))[0])
                elif o == "lb":
                    wr(a[0], struct.unpack("<b", self.load(addr, 1))[0])
                elif o == "lbu":
                    wr(a[0], self.load(addr, 1)[0])
                elif o == "sw":
                    self.store(addr, struct.pack("<I", r[reg(a[0])]))
                else:
                    self.store(addr, bytes([r[reg(a[0])] & 0xFF]))
            elif o == "beq":
                if r[reg(a[0])] == r[reg(a[1])]:
                    npc = prog.value(a[2])
            elif o == "bne":
                if r[reg(a[0])] != r[reg(a[1])]:
                    npc = prog.value(a[2])
            elif o == "j":
                npc = prog.value(a[0])
            elif o == "jal":
                r[31] = pc + 4
                npc = prog.value(a[0])
            elif o == "jr":
                npc = r[reg(a[0])]
            elif o == "syscall":
                code = r[2]
                if code == 1:
                    out.append(str(s32(r[4])))
                elif code == 4:
                    p, s = r[4], bytearray()
                    while self.load(p, 1)[0]:
                        s += self.load(p, 1)
                        p += 1
                    out.append(s.decode("latin1"))
                elif code == 11:
                    out.append(chr(r[4] & 0xFF))
                elif code == 10:
                    break
                else:
                    raise AsmError("unsupported syscall %d" % code)
            else:
                raise AsmError("unsupported instruction %r" % o)
            pc = npc
        self.stdout = "".join(out)
        return self
