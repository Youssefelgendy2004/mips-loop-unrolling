#!/usr/bin/env python3
"""Runs the 270-run grid (3 kernels x 3 factors x 30 sizes) on tools/mips_core.py.

For each run it records the kernel and whole-program instruction counts, the
static code size and the split by role (setup, element, loop control, leftover),
then derives time (IC x 985 ps), speedup and code growth and checks the model.
Writes results/raw_results.csv and results/model_check.csv.
"""

import csv
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools"))

import mips_core                     # noqa: E402
import gen_kernels                   # noqa: E402

RES = os.path.join(HERE, "results")
os.makedirs(RES, exist_ok=True)

BENCH = [("sum", "Summation"), ("copy", "Copy"), ("eadd", "Element-wise add")]
FACTORS = [1, 2, 4]

# Array sizes: tiny, awkward (not divisible by U), and large.
SIZES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 16, 17, 20, 24, 31, 32,
         33, 48, 63, 64, 65, 100, 128, 129, 256, 500, 1000]

# Component delays in ps (course delay model); the clock is the slowest class.
DELAY = dict(pc=30, imem=250, rf_read=150, rf_setup=100, alu=180, dmem=250,
             mux=25, ext=15)

CLS_DELAY = {
    "R":   DELAY["pc"] + DELAY["imem"] + DELAY["rf_read"] + DELAY["alu"] + DELAY["mux"] + DELAY["rf_setup"],
    "lw":  DELAY["pc"] + DELAY["imem"] + DELAY["rf_read"] + DELAY["alu"] + DELAY["dmem"] + DELAY["mux"] + DELAY["rf_setup"],  # MemtoReg mux
    "sw":  DELAY["pc"] + DELAY["imem"] + DELAY["rf_read"] + DELAY["alu"] + DELAY["dmem"],
    "beq": DELAY["pc"] + DELAY["imem"] + DELAY["rf_read"] + DELAY["alu"] + DELAY["mux"] + DELAY["ext"],
    "j":   DELAY["pc"] + DELAY["imem"],
}
T_CLK = max(CLS_DELAY.values())          # single-cycle clock = lw path


def ins_class(op):
    o = op["op"]
    if o in ("lw", "lb", "lbu"):
        return "lw"
    if o == "sw" or o == "sb":
        return "sw"
    if o in ("beq", "bne"):
        return "beq"
    if o in ("j", "jal", "jr"):
        return "j"
    return "R"


def run_one(kind, U, n):
    """Assemble the variant with NVAL=n, run it, return a measurement dict."""
    src = gen_kernels.program(kind, U)
    src = src.replace("NVAL:   .word 8", "NVAL:   .word %d" % n)
    asm = mips_core.assemble_source(src, name="%s_u%d_n%d" % (kind, U, n)).link()
    mach = mips_core.Machine(asm).run()
    k0, k1 = asm.kernel_range()
    mix = {}
    for op in asm.ops[k0:k1]:
        c = ins_class(op)
        mix[c] = mix.get(c, 0) + 1
    return {
        "bench": kind,
        "U": U,
        "n": n,
        "ic_kernel": mach.kernel_steps,
        "ic_total": mach.steps,
        "ic_static_kernel": k1 - k0,
        "ic_static_total": asm.text_words,
        "bytes_kernel": 4 * (k1 - k0),
        "bytes_total": 4 * asm.text_words,
        "dyn_setup": mach.role_steps.get("setup", 0),
        "dyn_elem": mach.role_steps.get("elem", 0),
        "dyn_cntl": mach.role_steps.get("cntl", 0),
        "dyn_cleanup": mach.role_steps.get("cln", 0) + mach.role_steps.get("clnctl", 0),
        "st_setup": asm.role_sizes().get("setup", 0),
        "st_elem": asm.role_sizes().get("elem", 0),
        "st_cntl": asm.role_sizes().get("cntl", 0),
        "st_cleanup": asm.role_sizes().get("cln", 0) + asm.role_sizes().get("clnctl", 0),
        "mix": mix,
        "stdout": mach.stdout.strip().splitlines()[0] if mach.stdout.strip() else "",
    }


def main():
    rows = []
    for kind, _ in BENCH:
        for n in SIZES:
            outs = {}
            for U in FACTORS:
                r = run_one(kind, U, n)
                outs[U] = r["stdout"]
                rows.append(r)
            # correctness: all three unroll factors must print the same thing
            if len(set(outs.values())) != 1:
                raise SystemExit("MISMATCH %s n=%d -> %r" % (kind, n, outs))

    # derived quantities
    base = {(r["bench"], r["n"]): r for r in rows if r["U"] == 1}
    for r in rows:
        b = base[(r["bench"], r["n"])]
        r["t_clk_ps"] = T_CLK
        r["time_ns_kernel"] = r["ic_kernel"] * T_CLK / 1000.0
        r["time_ns_total"] = r["ic_total"] * T_CLK / 1000.0
        r["speedup_kernel"] = b["ic_kernel"] / r["ic_kernel"] if r["ic_kernel"] else 1.0
        r["speedup_total"] = b["ic_total"] / r["ic_total"]
        r["code_growth_pct"] = 100.0 * (r["bytes_kernel"] / b["bytes_kernel"] - 1)
        r["ic_per_elem"] = r["ic_kernel"] / r["n"] if r["n"] else float("nan")
        r["mix_str"] = " ".join("%s:%d" % (k, r["mix"][k]) for k in sorted(r["mix"]))

    cols = ["bench", "U", "n", "ic_kernel", "ic_total", "ic_static_kernel",
            "ic_static_total", "bytes_kernel", "bytes_total", "t_clk_ps",
            "time_ns_kernel", "time_ns_total", "speedup_kernel", "speedup_total",
            "code_growth_pct", "ic_per_elem", "dyn_setup", "dyn_elem", "dyn_cntl",
            "dyn_cleanup", "st_setup", "st_elem", "st_cntl", "st_cleanup",
            "mix_str", "stdout"]

    with open(os.path.join(RES, "raw_results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(r[k], 6) if isinstance(r[k], float) else r[k]) for k in cols})

    # analytical model check
    # Paper Sec. IV: U=1: IC = P1 + n(c+B+1); U>=2: IC = G if n = 0,
    # else S + q(cU+B+2) + 1 + m(c+B+1), with q = n // U and m = n % U.
    CFG = {
        "sum":  dict(c=2, B=1, P1=5, G=6, S=8),
        "copy": dict(c=2, B=2, P1=6, G=7, S=9),
        "eadd": dict(c=4, B=3, P1=7, G=8, S=10),
    }

    def model_ic(kind, U, n):
        f = CFG[kind]
        c, B = f["c"], f["B"]
        if U == 1:
            return f["P1"] + n * (c + B + 1)
        if n == 0:
            return f["G"]
        q, m = divmod(n, U)
        return f["S"] + q * (c * U + B + 2) + 1 + m * (c + B + 1)

    model = []
    for r in rows:
        pred = model_ic(r["bench"], r["U"], r["n"])
        model.append(dict(bench=r["bench"], U=r["U"], n=r["n"],
                          ic_measured=r["ic_kernel"], ic_model=pred,
                          error=r["ic_kernel"] - pred))
    with open(os.path.join(RES, "model_check.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["bench", "U", "n", "ic_measured", "ic_model", "error"])
        w.writeheader()
        w.writerows(model)

    errs = [abs(m["error"]) for m in model]
    print("runs=%d  model max|error|=%d  model mean|error|=%.3f"
          % (len(rows), max(errs), statistics.mean(errs)))

    # console summary
    print("\n%-6s %-2s %6s %6s %8s %8s %8s" % ("bench", "U", "n", "IC", "ns", "speedup", "code%"))
    for kind, _ in BENCH:
        for U in FACTORS:
            r = [x for x in rows if x["bench"] == kind and x["U"] == U and x["n"] == 1000][0]
            print("%-6s %-2d %6d %6d %8.1f %8.3f %8.1f"
                  % (kind, U, r["n"], r["ic_kernel"], r["time_ns_kernel"],
                     r["speedup_kernel"], r["code_growth_pct"]))
    return rows


if __name__ == "__main__":
    main()
