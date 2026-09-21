# ORCA wB97M-V/def2-TZVP cross-validation — agentic 5×4 top binders

**Purpose — a spot-check warning, not a correctness verdict.** The FAO approach
optimizes against whatever scoring function it is given, and it beats the baselines
doing so; that is the validated part of the pipeline. This check exists to say: do
**not** take the GFN2-xTB *absolute values* seriously as physical gaps. The
molecule-by-molecule ranking table is in `../analysis/ORDERING_COMPARISON.md`.

**Result: the GFN2-xTB ordering does not survive wB97M-V/def2-TZVP.** Spearman rank
correlation between the study's xTB gaps and ORCA gaps on the *same geometries* is
**ρ = −0.15 over all 22 molecules (ρ = −0.31 over the 20 neutral ones)** — the xTB
ranking carries essentially no information about the DFT ranking, and what little
trend there is runs backwards.

## Setup

- Molecules: the best compound of every replicate from the five agentic 5×4 self-critic
  batches, deduplicated by InChIKey → 22 unique molecules (0.019–0.666 eV by xTB).
- Geometries: the **same** RDKit ETKDGv3 (seed `0xf00d`) + MMFF geometries the study's
  GFN2-xTB gaps were computed on (`hl_gap_module._smiles_to_xyz_and_charge`) — the
  comparison isolates the electronic-structure method.
- Level: ORCA 6.1.1, `WB97M-V def2-tzvp RIJCOSX defgrid3 tightscf`, singlepoint,
  4 procs / 4 GB (`make_orca_validation_subset.py` + `run_orca_validation.sh`).
- Run: 17:20 → 00:23 (≈6 h 22 m wall, including a 59-min battery sleep and one
  slow-SCF molecule, `LZAPZUGKAVWBQU`, ~55 min over the norm). **22/22 converged,
  zero failures**, including the charge −2 dianion `CTKUYSKFTGKDEW`.
- Per-molecule numbers: `orca_gaps.csv` (this dir); timings: `TIMING.md`.

## Headline numbers

| Statistic | value |
|---|---|
| Spearman ρ (xTB rank vs ORCA rank), all 22 | **−0.149** |
| Spearman ρ, 20 neutrals | **−0.311** |
| Pearson r (raw gaps) | −0.212 |
| Regression slope (ORCA ~ xTB) | −1.05 |
| ORCA gap range | 5.91 – 9.15 eV (mean 8.09) |
| Mean ORCA gap of the 19 xTB "good leads" (≤0.5 eV) | 8.15 eV — indistinguishable from the set mean |

No single orbital drives the disagreement: ORCA HOMO energies correlate +0.05 with the
xTB gap rank, LUMO energies −0.11. The scatter is spread over both bands
(HOMO −4.2…−9.7 eV; LUMO −1.5…+5.1 eV).

## What the disagreement looks like

| Molecule (proposer) | xTB gap (xTB rank) | ORCA gap (ORCA rank) |
|---|---|---|
| BLHNCNBBUIRSMT (deepseek) — deepseek's 100%-GL flagship | 0.019 (1) | 8.93 (18) |
| BZJGIJGLCDYIHL (gpt-5.2) | 0.078 (4) | 9.02 (21) |
| RCYATRDGVIUDPL (gpt-5.2) | 0.034 (2) | 8.12 (11) |
| WGAZMUFGRINJRT (gpt-5.2) | 0.036 (3) | 7.72 (7) |
| CTKUYSKFTGKDEW (haiku, charge −2) | 0.087 (5) | **5.91 (1)** |
| LZAPZUGKAVWBQU (Gemini) | 0.327 (20) | **6.79 (2)** |
| STIAULBRJUCRLL (Gemini) | 0.639 (21) | **7.10 (3)** |

The two molecules xTB ranked *worst* — Gemini's dicyanovinyl-aminated anthracenes
(donor–acceptor push–pull systems) — are among the **best** at wB97M-V, while xTB's
very best (small nitrile-substituted aromatics) are mid-to-worst at DFT. The overall
spread at ORCA is large (5.9–9.2 eV), so the failure is not a compressed scale —
the methods genuinely disagree about which structures are low-gap.

## Reading for the study

1. **The absolute xTB gaps (~1–3 eV) are ~3× too small** versus wB97M-V fundamental
   gaps, as expected for semi-empirical tight-binding orbitals; only *relative*
   agreement could have saved the good-lead threshold — and it does not hold.
2. **The 0.5 eV good-lead threshold does not transfer**: at ORCA there is no gap in
   the 0.5 eV range at all; the xTB good leads are indistinguishable from the rest
   (8.15 vs 8.09 eV mean).
3. **xTB's known weakness is exactly where the study's models converged**: donor–
   acceptor (push–pull) systems with amino donors and nitrile acceptors, where
   charge-transfer gaps are badly represented by minimal-basis tight-binding. The
   optimizers that explored that chemistry (Gemini, haiku's dianion) were the ones
   xTB mis-ranked most.
4. This validation covers **vertical singlepoint gaps on MMFF geometries** — the same
   protocol as the study, so it is the right comparison, but neither method's numbers
   here are vertical excitations or adiabatic gaps; they are orbital-energy
   differences only.

## Caveats

- n=22, one molecule per replicate (duplicates deduplicated); a broader subset could
  firm up the (non-)correlation, but the signal is already decisive (ρ ≈ 0 ± 0.2).
- Two charged species (−2 and −1) behave differently at both levels; excluding them
  makes the disagreement stronger, not weaker.
- MMFF geometries (not optimized at either electronic level) — consistent across
  methods, but singlepoint gaps on unoptimized geometries add noise to both.
- `tightscf` was used uniformly; the slow-converging `LZAPZUGKAVWBQU` (75+ min SCF)
  did converge, and its ORCA rank (2) is not an artifact of non-convergence.

## Sources

- `agentic_5x4_top/` — per-molecule `geom.xyz`, `.inp`, `.out` (22/22 with final
  single-point energies), `manifest.csv`, `orca_gaps.csv` (merged xTB + ORCA results).
- `TIMING.md` — per-molecule run times.
- `../naphthalene_sp/` — calibration run (2:57, first methods-vs-methods datapoint).
- Generator/runner: `code_hl/make_orca_validation_subset.py`, `code_hl/run_orca_validation.sh`.
- Study context: `../analysis/PROPOSER_COMPARISON_5.md` (the ranking being tested).