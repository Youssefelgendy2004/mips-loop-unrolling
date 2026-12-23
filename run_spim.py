#!/usr/bin/env python3
"""Functional check in SPIM 8.0, the simulator behind QtSPIM.

Runs the nine kernel programs at 17 array lengths and requires the three
unrolling factors of each benchmark to print the same output.
Writes results/spim_verification.csv. Set SPIM=/path/to/spim to use another build.
"""
import csv
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))
import gen_kernels                       # noqa: E402
import run_experiments as RX             # noqa: E402

SPIM = os.environ.get("SPIM", "spim")          # your own spim; QtSPIM installs one
EXC = os.environ.get("SPIM_EXC", "")           # optional exceptions.s if your spim needs it
RES = os.path.join(HERE, "results")
BENCH = [b for b, _ in RX.BENCH]

# Every residue mod 4 is covered, so the leftover loop is exercised.
SIZES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 17, 33, 64, 129, 1000]


def run(path):
    r = subprocess.run([SPIM] + (["-exception_file", EXC] if EXC else []) + ["-file", path],
                       capture_output=True, text=True, timeout=300)
    out = r.stdout
    if "Cannot open" in out or "Error" in out or r.returncode != 0:
        raise RuntimeError("SPIM failed on %s\n%s\n%s" % (path, out, r.stderr))
    # drop spim's banner lines
    lines = [ln.rstrip() for ln in out.splitlines()
             if ln.strip() and not ln.startswith(("SPIM Version", "Copyright",
                                                  "All Rights", "See the file",
                                                  "Loaded:"))]
    return " ".join(" ".join(lines).split())


def main():
    if not shutil.which(SPIM):
        raise SystemExit("spim not found at %s (set SPIM=...)" % SPIM)
    os.makedirs(RES, exist_ok=True)
    import tempfile
    tmp = tempfile.mkdtemp(prefix="spim_")
    rows = []
    try:
        for bench in BENCH:
            for n in SIZES:
                outs = {}
                for U in RX.FACTORS:
                    src = gen_kernels.program(bench, U).replace(
                        "NVAL:   .word 8", "NVAL:   .word %d" % n)
                    p = os.path.join(tmp, "%s_u%d_n%d.asm" % (bench, U, n))
                    with open(p, "w") as f:
                        f.write(src)
                    o = run(p)
                    outs[U] = o
                    rows.append(dict(bench=bench, U=U, n=n, spim_output=o))
                if len(set(outs.values())) != 1:
                    raise SystemExit("SPIM OUTPUT MISMATCH %s n=%d %r" % (bench, n, outs))
                print("  %-5s n=%-5d OK  %s" % (bench, n, list(outs.values())[0][:60]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    with open(os.path.join(RES, "spim_verification.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["bench", "U", "n", "spim_output"])
        w.writeheader()
        w.writerows(rows)
    print("\nall %d SPIM runs passed; wrote results/spim_verification.csv" % len(rows))


if __name__ == "__main__":
    main()
