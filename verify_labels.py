#!/usr/bin/env python3
"""Kernel code size read from the MARS symbol table.

For each kernel program, bytes = address(kernel_end) - address(kernel_begin),
taken from tools/mars_dump.py, and compared with the size from tools/mips_core.py.
Writes results/mars_label_sizes.csv.
"""
import csv
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))
import mips_core                     # noqa: E402

DUMP = os.path.join(HERE, "tools", "mars_dump.py")
RES = os.path.join(HERE, "results")


def labels(path):
    r = subprocess.run([sys.executable, DUMP, path], capture_output=True, text=True)
    out = r.stdout
    d = {}
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and re.match(r"^0x[0-9a-f]{8}$", parts[0]):
            for name in parts[1:]:
                d[name] = int(parts[0], 16)
    return d


def main():
    rows = []
    for bench in ("sum", "copy", "eadd"):
        for U in (1, 2, 4):
            p = os.path.join(HERE, "kernels", "%s_u%d.asm" % (bench, U))
            d = labels(p)
            size_mars = d["kernel_end"] - d["kernel_begin"]
            a = mips_core.assemble_file(p).link()
            k0, k1 = a.kernel_range()
            size_harness = 4 * (k1 - k0)
            rows.append(dict(bench=bench, U=U,
                             kernel_begin=d["kernel_begin"], kernel_end=d["kernel_end"],
                             mars_bytes=size_mars, harness_bytes=size_harness,
                             delta=size_mars - size_harness,
                             text_bytes=4 * a.text_words))
            print("%-5s U=%d  0x%08x..0x%08x  %3d bytes (%2d insns)   harness %3d  %s"
                  % (bench, U, d["kernel_begin"], d["kernel_end"], size_mars,
                     size_mars // 4, size_harness,
                     "OK" if size_mars == size_harness else "MISMATCH"))
    os.makedirs(RES, exist_ok=True)
    with open(os.path.join(RES, "mars_label_sizes.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["delta"] != 0]
    print("\n%s" % ("all nine regions agree" if not bad else "MISMATCHES: %r" % bad))


if __name__ == "__main__":
    main()
