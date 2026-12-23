#!/usr/bin/env python3
"""Print the MARS symbol table of one program: one "0xADDRESS label" line per label.

These are the addresses MARS shows in its Labels window. verify_labels.py uses
kernel_end - kernel_begin from this output as the MARS-side kernel size.

Usage: python3 tools/mars_dump.py program.asm
Needs Java and MARS 4.5: put Mars4_5.jar in the project folder or set MARS_JAR.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = os.environ.get("MARS_JAR", os.path.join(HERE, "..", "Mars4_5.jar"))
CP = os.pathsep.join([JAR, HERE])


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: mars_dump.py program.asm")
    if not os.path.exists(os.path.join(HERE, "MarsSymbols.class")):
        subprocess.run(["javac", "-cp", JAR, "-d", HERE,
                        os.path.join(HERE, "MarsSymbols.java")], check=True)
    r = subprocess.run(["java", "-cp", CP, "MarsSymbols", os.path.abspath(sys.argv[1])],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    lines = sorted(ln for ln in r.stdout.splitlines() if ln.startswith("0x"))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
