# Loop unrolling on a single-cycle MIPS core

**Experiment video:** [Google Drive folder](https://drive.google.com/drive/folders/1qMLWTYEQ0z3TnBXxLJDvJiLXJq85tvsv)

**Research question.** How do the loop-unrolling factor and array size shape the
execution-time/code-size trade-off in single-cycle MIPS programs?

**Answer.** For arrays of at least four elements, unroll by four with a scalar cleanup
loop (1.45–1.66× faster for 2.1–2.7× the kernel code at n = 1000); for shorter arrays,
do not unroll (up to 30.8 % slower at n = 1).

This folder holds the tested MIPS programs, the measurement scripts, the results
spreadsheet, the figures and the IEEE paper.

---

## 1. Headline results (n = 1000, T_clk = 985 ps)

| Kernel | U | Instructions | Time (ns) | Speedup | Code (bytes) | Code growth |
|---|---|---|---|---|---|---|
| Summation | 1 | 4 005 | 3 945 | 1.000 | 36 | 0 % |
| | 2 | 3 509 | 3 456 | 1.141 | 80 | +122 % |
| | 4 | 2 759 | 2 718 | 1.452 | 96 | +167 % |
| Copy | 1 | 5 006 | 4 931 | 1.000 | 44 | 0 % |
| | 2 | 4 010 | 3 950 | 1.248 | 92 | +109 % |
| | 4 | 3 010 | 2 965 | 1.663 | 108 | +145 % |
| Element-wise add | 1 | 8 007 | 7 887 | 1.000 | 60 | 0 % |
| | 2 | 6 511 | 6 413 | 1.230 | 128 | +113 % |
| | 4 | 5 261 | 5 182 | 1.522 | 160 | +167 % |

Time = instructions × 985 ps (the `lw` path, including the write-back mux).
Break-even lengths: `n* = 4` for U = 4 in all three kernels; `n* = 10 / 6 / 4` for
U = 2 (summation / copy / element-wise add). Whole-program speedup at n = 1000:
1.10–1.13×.

---

## 2. Folder layout

```
deliverables/
├── README.md               this file
├── REFERENCES.md           the paper's 12 references with DOI or official links
├── kernels/                9 programs: {sum,copy,eadd}_u{1,2,4}.asm
├── gen_kernels.py          writes kernels/ (single source of truth)
├── run_experiments.py      270-run grid -> results/raw_results.csv, model_check.csv   *
├── run_mars.py             the same grid in MARS 4.5 -> results/mars_*.csv            *
├── run_spim.py             SPIM verification pass -> results/spim_verification.csv    *
├── verify_labels.py        code sizes from MARS's symbol table                        *
├── make_figures.py         paper/figures/*.pdf|png
├── make_spreadsheet.py     results/results.xlsx
├── tools/                  mips_core.py (our counting harness), mars_dump.py (see §3)
├── results/                results.xlsx (all data in one workbook) + the CSVs it is built from
├── paper/                  figures/ (all paper figures, PDF and PNG)
├── QtSPIM screenshots/     the 9 programs run in QtSPIM 9.1.24, n = 8 (console output)
├── MARS screenshots/       the 9 programs run in MARS 4.5, n = 8 (Instruction Counter)
└── Presentation.pptx       the project presentation
```

Scripts marked `*` use `tools/` and, for MARS or SPIM, your own installation (§3).

---

## 3. What each script needs

| Script | Needs |
|---|---|
| `gen_kernels.py` | Python 3 only |
| `make_figures.py`, `make_spreadsheet.py` | `numpy matplotlib openpyxl` |
| `run_experiments.py` | `tools/mips_core.py` |
| `run_mars.py` | MARS 4.5 jar, Java, `tools/mips_core.py` |
| `run_spim.py` | `spim` (from QtSPIM or any SPIM install) |
| `verify_labels.py` | `tools/mips_core.py`, `tools/mars_dump.py`, MARS 4.5 jar, Java |

The `.asm` programs themselves need nothing but MARS 4.5 or QtSPIM.

### Contents of `tools/`

| File | What it is |
|---|---|
| `mips_core.py` | our independent assembler and interpreter (the "harness"). It does not call MARS or read saved results. Its machine code is bit-identical to MARS's `.text` dump and its counts equal MARS's on all nine programs. |
| `mars_dump.py`, `MarsSymbols.java/.class` | print the MARS symbol table (label addresses) through the MARS API |

MARS and SPIM are not bundled. For the MARS scripts, put your MARS 4.5 jar in this
folder as `Mars4_5.jar` or set `MARS_JAR=path/to/Mars.jar`. For `run_spim.py`, have
`spim` on your PATH or set `SPIM=path/to/spim` (QtSPIM includes it).

---

## 4. How to run

**One program in the MARS GUI:** open MARS 4.5, then File → Open →
`kernels/sum_u4.asm`, Run → Assemble (F3), Run → Go (F5). Tools → Instruction Counter
gives the count. The array length is the `NVAL` word in `.data`.

**Command line:**

```bash
java -jar Mars4_5.jar nc ic me kernels/sum_u4.asm   # MARS: output 140, 248 instructions (n = 8)
spim -file kernels/sum_u4.asm                       # SPIM: same output
```

Expected output: n = 8 → 140 / 140 / 288 (summation / copy / element-wise add);
n = 1000 → 1 505 500 / 1 505 500 / 4 004 000. Every unrolling factor prints the same value.

**Regenerate everything** (Python 3.9+, Java, `pip install numpy matplotlib openpyxl`):

```bash
python3 gen_kernels.py        # the 9 programs
python3 run_experiments.py    # 270-run grid -> results/raw_results.csv, model_check.csv
python3 run_mars.py           # same grid in MARS 4.5 (~15 min) -> results/mars_*.csv
python3 run_spim.py           # SPIM check -> results/spim_verification.csv
python3 verify_labels.py      # code sizes from MARS labels -> results/mars_label_sizes.csv
python3 make_figures.py       # -> paper/figures/
python3 make_spreadsheet.py   # -> results/results.xlsx
```

The paper itself is submitted separately; its figures are in `paper/figures/`.

---

## 5. Design decisions

1. **Same loop shape in all unrolled programs:** unrolled block, trigger test, scalar
   leftover loop. Only the factor changes.
2. **Same code for every array size:** the length is a data word (`NVAL`), not an
   immediate.
3. **The U = 1 baseline is the naive loop**, with one pointer comparison per element.
4. **One clock period for every version** (985 ps), so speedup is a ratio of
   instruction counts.
5. **Code size is measured on the kernel region** (`kernel_begin` to `kernel_end`).
6. **Setup, element work, loop control and leftover handling are counted separately**,
   using the kernel labels (`main_loop`, `cleanup`, `cl_loop`).
---


