# FAO_MOLPROP_CLI

Adversarial molecule design on the command line, and the benchmark study built
around it. A **proposer** LLM designs molecules for an objective, calling
chemistry + scoring tools to build and evaluate them; an **adversary** LLM
critiques each proposal; the proposer refines until it signals `Done`. Every
step is written to a timestamped Markdown report with a JSON messages sidecar
alongside it, so a stopped run can be resumed.

There are **two objectives (arms)**, each with its own copy of the pipeline:

| Arm | Directory | Objective | Scorer |
|-----|-----------|-----------|--------|
| Docking | `code/` | best (most negative) docking score against a protein target, default HMGCR | AutoDock Vina via **dockstring**, plus a pocket-contact check |
| HL gap | `code_hl/` | HOMO–LUMO gap | **GFN2-xTB** via `tblite` (ORCA DFT single points for cross-validation) |

Proposers and adversaries can be **OpenAI**, **Anthropic**, **Gemini**, or any
**Ollama**-served model (hosted cloud or a local daemon), in any pairing —
including a model critiquing itself (the self-critique ablation).

`molopt.py` is a single-file CLI port of `Ollama_MolOpt.ipynb`, which is kept in
the repo as the reference/source of truth for the prompts.

## What it does

Headless loop, one target at a time:

1. The proposer is seeded with a starting molecule/score list
   (`adversarial_set.md`) and reasoning instructions.
2. It reasons about the data and calls **chemistry tools** (grow a scaffold,
   swap groups, dock or compute a gap, check drug-likeness, …) to explore
   chemical space.
3. Each proposal is sent to the **adversary**, which finds flaws in the
   reasoning / estimated scores and suggests modifications.
4. The proposer revises in light of the critique. The loop ends when it replies
   `Done` (robustly detected: a trailing standalone `Done` after a final
   proposal counts) or when `--max-turns` is hit.

Docking is done with **dockstring** against a receptor (default target HMGCR);
the prepared DUD-E receptor `.pdb` files live at the repo root. Docking works
for any of dockstring's 58 targets; the `dock_and_get_interacting_residues`
residue-contact report additionally needs a prepared receptor PDB on disk.
Targets with a receptor PDB available are **HMGCR, ADRB1, ADRB2, MAOB, DRD2**
(mapped in `RECEPTOR_FILES` in `code/docking_module.py`). Scoring is the
runtime bottleneck, not the LLM.

## Architecture

- **Providers** — any of four, on either side of the loop:
  - **Ollama** (`molopt.py`), function-calling. Hosted default
    `https://ollama.com` with a bearer token, or a local daemon via
    `--ollama-host http://localhost:11434`. `--think`/`--no-think`
    auto-enables thinking for models that support it (the built-in set all do;
    `NO_THINK_MODELS` is empty).
  - **OpenAI** — Responses API (`client.responses.create`).
  - **Anthropic** — Messages API (`client.messages.create`), with an explicit
    `base_url="https://api.anthropic.com"` (overridable via
    `--anthropic-base-url`) so it bypasses any ambient `ANTHROPIC_BASE_URL`
    pointing at a local proxy.
  - **Gemini** — `google-genai`, native function calling (`molopt_oa.py` only).
  SDKs are lazy-imported so a missing dep doesn't block the others.
- **Two entry points per arm** — `molopt.py` leads with an Ollama proposer
  (`--adversary openai|anthropic|ollama`); `molopt_oa.py` leads with a
  closed-weight proposer (`--start openai|anthropic|gemini`,
  `--adversary openai|anthropic|gemini`). Passing the same provider on both
  sides gives self-critique.
- **Chemistry tools** — shared within each arm:
  - `MolPropOp.py`: `grow_cycle`, `replace_groups`, `make_random_list`,
    `related`, `lipinski`
  - `docking_module.py` (docking arm): `dock_and_get_interacting_residues`,
    `calculate_SAS_and_NP`, plus the shared mutable `scoring_args`
    (`[cpu_count, protein]`) and the NumPy-2 `np.in1d` shim.
  - `hl_gap_module.py` (HL arm): `calculate_HL_gap` (GFN2-xTB via `tblite`,
    RDKit ETKDGv3 + MMFF geometry), `calculate_SAS_and_NP`, and its own
    `scoring_args` (`[cpu_count, method]`).
- **Robustness** — auto-retry on connection errors (`--max-retries`,
  `--api-timeout`); tool-call exceptions are fed back to the model for
  self-correction; `--max-tool-calls` caps per-turn tool **rounds** (once hit, a
  text-only summary is forced — a stuck model can't loop forever); invalid
  substituents are surfaced to the model as `invalid SMILES, skipped` entries so
  it stops retrying them. `--mock-tools` swaps the real scorer for an instant
  synthetic score, for smoke-testing the loop without the CPU cost.

## Repository layout

```
code/                           # DOCKING arm
  molopt.py                     # CLI: Ollama proposer + OpenAI/Anthropic/Ollama adversary
  molopt_oa.py                  # CLI: OpenAI/Anthropic/Gemini proposer (--start) + adversary
  docking_module.py             # dockstring docking, residue contacts, SAS/NP scoring
  MolPropOp.py                  # molecular-property operations (grow/replace/...)
  adversarial_set.md            # starting molecule/score list fed to the model
  mock_tools.py                 # --mock-tools synthetic-score stand-in
  vina_dock.py                  # standalone Vina harness incl. blind pocket detection
  verify_results.py             # verify a run's final molecules; store them in sqlite
  test_models.py                # smoke-test candidate Ollama cloud models
  _gemini_smoke.py              # one-shot smoke test for GeminiActor tool-calling
  # --- study: run ---
  run_replicates.py             # N replicates of each adversary set; writes a manifest
  run_zero_few_shot.py          # non-agentic baselines: zero-/few-/frag-shot, 12 proposers
  run_ga_baseline.py            # non-LLM baseline: GA on real Vina fitness (--pool frag10|full)
  make_first_response_baseline.py  # turn-1-only baseline, mined from agentic transcripts
  # --- study: analyse ---
  analyze_replicates.py         # final compounds per set/replicate (CSVs + stats + plots)
  analyze_shot_vs_agentic_stats.py # replicate-level stats: shots vs agentic vs GA
  analyze_fragment_usage.py     # does frag-shot actually use the suggested fragments?
  smiles_validity.py            # SMILES validity rates per workflow (both arms)
  smiles_list_validity.py       # validity of design-list lines
  smiles_validity_clean.py      # validity on cleaned tokens
  sample_list_invalid.py        # sample/characterise invalid tokens
  statin_similarity_tanimoto.py        # ECFP/Tanimoto vs the six known statins
  statin_pharmacophore_count_cosine.py # ODDT count-cosine pharmacophore metric
  statin_pharmacophore_featmap_sym3d.py # symmetric multi-conformer RDKit FeatMap 3D
  # --- study: figures / structures / publishing ---
  make_grid_images.py           # grids for the 5-proposer 5x4 study
  make_baseline_grid_images.py  # grids for the zero-/few-/frag-shot baselines
  make_ablation_grid_images.py  # grids for the self-critique ablation
  make_ga_grid_images.py        # grids for the GA baseline
  make_first_response_grid_images.py # grids for the first-response baseline
  make_top_binder_sdfs.py                 # real-dock each proposer's top binder -> SDF
  make_top_binder_sdfs_10x8_selfcritic.py # same, 10x8 self-critique batches
  make_baseline_top_binder_sdfs.py        # same, baseline conditions
  make_first_response_top_sdfs.py         # same, first-response baseline (docking only)
  publish_batches.py            # one-way sync of the public share -> results/published/
code_hl/                        # HL-GAP arm (same pipeline, GFN2-xTB objective)
  molopt.py, molopt_oa.py       # as above, but --method GFN2-xTB instead of --protein
  hl_gap_module.py              # GFN2-xTB HOMO-LUMO gap via tblite + SAS/NP
  MolPropOp.py, adversarial_set.md, mock_tools.py
  run_replicates.py, run_zero_few_shot.py, run_ga_baseline.py
  analyze_replicates.py, analyze_shot_vs_agentic_stats.py
  make_grid_images.py, make_grouped_grid_images.py, make_summary_tables.py
  make_orca_validation_subset.py  # ORCA 6 single-point inputs for the top compounds
  run_orca_validation.sh          # resumable detached ORCA runner
  run_hl_ollama_nothink_5x4.sh    # kimi no-think ablation launcher
Ollama_MolOpt.ipynb             # original notebook (reference, not deleted)
GPT_ANT_zero-shot.py            # superseded prototype -> code/run_zero_few_shot.py --shot zero
GPT_ANT_ONE_SHOT.py             # superseded prototype -> code/run_zero_few_shot.py --shot few
new_models_to_add.txt           # candidate cloud model names (with -cloud suffix)
.env.example                    # copy to .env and fill in API keys
requirements.txt                # full deps (base + chem stack + LLM SDKs + tblite)
requirements-base.txt           # minimal build deps (setuptools/wheel/six)
requirements-oddt.txt           # optional: oddt (heavier scientific stack)
suppressing_rdkit_smiles_errors.md  # drop-in fix to silence RDKit parse logs
HMGCR_dude_receptor_2.pdb       # HMGCR receptor used by the code (via RECEPTOR_FILES)
HMGCR_dude_receptor.pdb         # older copy, kept as a backup; not referenced by the code
dude_receptor_ADRB1.pdb         # ADRB1 receptor for residue-contact analysis
dude_receptor_ADRB2.pdb         # ADRB2 receptor for residue-contact analysis
MAOB-Dud-e-receptor.pdb         # MAOB receptor for residue-contact analysis
DRD2_target.pdb                 # DRD2 receptor (converted from DRD2_target.pdbqt via Open Babel)
molecules.sqlite                # accumulated verified molecules + recomputed metrics
results/                        # timestamped session reports (.md) + JSON message sidecars
results/published/              # committed public raw-data share (see below)
results/batches/                # working study output; a separate private repo, gitignored here
```

### `results/published/`

The committed public raw-data share of the study, written from the private
working tree by `code/publish_batches.py` (one-way copy, never deletes, records
every file's source path + sha256 in `manifest.json`):

| Directory | Contents |
|---|---|
| `transcripts/` | raw session transcripts (`.md` + `.json` sidecars) per replicate; `hl_*` = HL arm, the rest docking |
| `compounds/` | scored per-compound records: `compounds_*.csv`, `summary_*.csv`, `best_per_replicate_*.csv`, `tool_usage_*.csv`; plus the non-LLM GA baseline (`ga_baseline/`, `hl_ga_baseline/`) with its full per-generation evaluation log |
| `structures/` | SDF files, incl. `first_response_5x4/` top binders |
| `images/`, `hl_images/` | grid figures and score plots for each arm |
| `orca_validation/` | ORCA single-point validation of the top HL compounds |

Derived analysis documents (validity tables, `FINAL_TABLES.md`, the statin
similarity write-ups) stay in the private `fao_batches` repo; see
`results/published/README.md` for the full layout and provenance.

## Install

Install in this **specific order** — it matters because `oddt` has been
unmaintained for years and breaks the rest of the stack if installed normally.
Install the build tools first, then `oddt` *without build isolation* (so it
reuses the setuptools/wheel just installed instead of trying to fetch its own,
ancient build deps), then everything else last.

```bash
python3 -m venv fao-env
source fao-env/bin/activate

# 1) build tools first (oddt's --no-build-isolation install needs them present)
pip install -r requirements-base.txt        # setuptools, wheel, six

# 2) oddt, installed WITHOUT build isolation (unmaintained; would otherwise fail
#    to build and/or drag in incompatible deps). Required by docking_module.py.
pip install --no-build-isolation -r requirements-oddt.txt   # oddt

# 3) all other packages last (rdkit, dockstring, pyscf, openbabel-wheel, tblite,
#    ollama, openai, anthropic, google-genai, ...)
pip install -r requirements.txt
```

> **Activate the venv before running anything** (`source fao-env/bin/activate`), not just
> `fao-env/bin/python ...`. The openbabel Python bindings and the `obabel` CLI that dockstring
> shells out to both need `fao-env/bin` on PATH; without activation `import oddt` crashes with
> `AttributeError: ...OBElementTable` and docking fails with `FileNotFoundError: obabel`.

> **Analysis-only extras**, listed as comments in `requirements.txt` rather than
> installed by default: `pandas` + `matplotlib` (both arms'
> `analyze_replicates.py` and most `make_*` scripts), `statsmodels` + `tabulate`
> (`analyze_shot_vs_agentic_stats.py`), and `scikit-fingerprints`
> (`statin_similarity_tanimoto.py`). `pip install` them in the activated venv
> when you need them.

> **Why the order matters:** `oddt` is unmaintained and its build is fragile. If
> you `pip install -r requirements.txt` first and then `oddt`, or let `oddt`
> build in isolation, it can pull an incompatible NumPy / fail to compile, which
> breaks `docking_module.py`. Installing build tools → `oddt` with
> `--no-build-isolation` → the rest avoids that. `docking_module.py` also
> applies an `np.in1d -> np.isin` shim at import time for NumPy 2.x, since oddt
> 0.7 otherwise crashes on NumPy 2.
>
> Note: `openbabel-wheel` and `rdkit` are pip-installable wheels on macOS/manylinux.

The ORCA cross-validation step (`code_hl/run_orca_validation.sh`) needs a local
**ORCA 6** install plus OpenMPI; it is not pip-installable and is only required
to reproduce the DFT validation, not the study itself.

## Configure

Copy `.env.example` to `.env` and fill in keys, **or** export them in your shell
(`source ~/.zshrc` if they live there). Real environment variables always override
`.env`, which is only read from the directory you run the CLI from.

| Variable          | Used by                          | Required?                          |
|-------------------|----------------------------------|------------------------------------|
| `OLLAMA_API_KEY`  | Ollama proposer/adversary (hosted endpoint) | yes for `https://ollama.com`; no for local daemon |
| `OPENAI_API_KEY`  | OpenAI proposer/adversary        | only if using OpenAI |
| `ANTHROPIC_API_KEY` | Anthropic proposer/adversary   | only if using Anthropic |
| `GEMINI_API_KEY`  | Gemini proposer/adversary (`molopt_oa.py`) | only if using Gemini |

## Usage

```bash
# list the built-in Ollama model set, then run with the default model
python3 code/molopt.py --list-models
python3 code/molopt.py --protein HMGCR

# specific cloud model (API name, no '-cloud' suffix) with think forced on
python3 code/molopt.py --model gemma4:31b --think

# Anthropic adversary instead of the default OpenAI one
python3 code/molopt.py --model qwen3.5:397b \
  --adversary anthropic --adversary-model claude-haiku-4-5-20251001

# Ollama self-critique: the same model on both sides of the loop
python3 code/molopt.py --model kimi-k2.6 --adversary ollama

# quick chemistry-stack check with no LLM keys
python3 code/molopt.py --self-test
```

`molopt_oa.py` leads with a closed-weight proposer: `--start openai|anthropic|gemini`
picks the tool-calling proposer and `--adversary openai|anthropic|gemini` the
critic (defaulting to a different provider than `--start`). Passing the same
provider to both gives self-critique. Otherwise the loop and outputs are
identical to `molopt.py`.

```bash
python3 code/molopt_oa.py --protein HMGCR --start openai \
  --openai-model gpt-5.2 --anthropic-model claude-haiku-4-5-20251001
python3 code/molopt_oa.py --protein HMGCR --start gemini --adversary gemini
python3 code/molopt_oa.py --self-test
```

The HL arm is the same, with `--method` in place of `--protein`:

```bash
python3 code_hl/molopt.py --method GFN2-xTB --model deepseek-v4-pro
python3 code_hl/molopt_oa.py --start gemini --adversary openai
```

See `--help` on any of them for the full option lists.

### Key flags

| Flag | Default | Purpose |
|------|---------|---------|
| `--protein` | `HMGCR` | Docking target (docking arm). Docking works for any of dockstring's 58 targets; residue-contact analysis needs a receptor PDB on disk (HMGCR, ADRB1, ADRB2, MAOB, DRD2). |
| `--method` | `GFN2-xTB` | HL arm only, in place of `--protein`; `GFN1-xTB` and `IPEA1-xTB` also available. |
| `--model` | `deepseek-v4-pro` | Ollama proposer for `molopt.py` (API name, no `-cloud` suffix). |
| `--start` | `openai` | `molopt_oa.py` only: which provider proposes (`openai`, `anthropic`, `gemini`). |
| `--adversary` | `openai` (`molopt.py`) / other-than-`--start` (`molopt_oa.py`) | Critic provider. `molopt.py`: `openai`, `anthropic`, `ollama`. `molopt_oa.py`: `openai`, `anthropic`, `gemini`. |
| `--adversary-model` | per provider | `gpt-5.2` (openai), `claude-haiku-4-5-20251001` (anthropic), `gemini-3-flash-preview` (gemini), same as `--model` (ollama self-critique). |
| `--max-turns` | `20` | Safety cap on adversary↔proposer turns. |
| `--max-tool-calls` | `12` | Per-turn cap on tool-calling **rounds** (each round may batch several calls); forces a text summary once hit. |
| `--max-retries` | `3` | Retries on API/Ollama connection errors. |
| `--api-timeout` | provider default | Per-request timeout, seconds. |
| `--ollama-host` | `https://ollama.com` | Use `http://localhost:11434` for a local daemon. |
| `--context-file` | `<arm>/adversarial_set.md` | Starting molecule/score list. Ignored when `--resume` is given. |
| `--resume` | off | Resume a prior run from its JSON sidecar; skips context seeding + the initial model turn and continues from the last assistant message. |
| `--results-dir` | `./results` | Where timestamped reports + sidecars are written. |
| `--trace` | off | Write the full thinking + tool-call trace into the results `.md`. |
| `--mock-tools` | off | Replace the real scorer with an instant synthetic value (loop smoke-test). |
| `--rdkit-verbose` | off | Re-enable RDKit `SMILES Parse Error` stderr (silenced by default). |
| `--quiet` | off | Suppress thinking/content/tool prints to stdout. |
| `--self-test` | — | Run the chemistry tools directly with no LLM keys, then exit. |
| `--list-models` | — | Print the built-in Ollama model list and exit. |

## Models

The built-in Ollama set (`--list-models`) is the cloud catalog with the
`-cloud`/`:cloud` suffix dropped — that suffix is a catalog label; the **chat API
name drops it** (e.g. `gemma4:31b-cloud` → `gemma4:31b`, `glm-5.2:cloud` →
`glm-5.2`). `new_models_to_add.txt` lists the catalog names; the CLIs use the
stripped API names. All five models in `OLLAMA_MODELS` support thinking +
tool-calling simultaneously (verified by `test_models.py`), so `NO_THINK_MODELS`
is empty; the old model list and old no-think set are kept as comments for
backwards compatibility.

`OLLAMA_MODELS` is a convenience list, **not** the study's proposer set:
`--model` accepts any API name, and the baselines additionally used
`kimi-k2.6`, `nemotron-3-nano/super/ultra` and `gpt-oss:20b/120b`
(see `MODELS` in `run_zero_few_shot.py`).

## Outputs

Each run writes `results/<model>_<target>_<timestamp>.md` containing the turn
headers, the proposer's proposals, and the adversary feedback (`<target>` is the
protein for the docking arm, the method for the HL arm). By default only terse
section headers + text go to the `.md`; the full thinking/tool-call trace goes
to stdout (use `--trace` to include it in the `.md` too). The final line reports
the terminal status: `# Session end: Done` (model signalled Done) or a
`MAX_TURNS` message.

### Example: DeepSeek-v4-pro + Claude adversary optimizing HMGCR

```bash
python3 -u code/molopt.py --protein HMGCR --model deepseek-v4-pro \
  --adversary anthropic --adversary-model claude-haiku-4-5-20251001 \
  --max-turns 2 --max-tool-calls 3
```

`--max-tool-calls 3` is the practical ceiling: each `grow_cycle` docks ~45
molecules, so the default `12` would mean ~540 dockings per turn (~75 min/turn).
`3` keeps a turn to ~135 dockings (~15-20 min) while still letting the model
explore before the adversary critiques. (Once the cap is hit the model is
nudged to emit a text summary — *without* saying `Done` — so the adversary
loop still runs.)

This run was **started fresh, killed during Turn 1, then resumed** from its JSON
sidecar (`--resume results/deepseek-v4-pro_HMGCR_2026-06-29_10-29-38.json`). The
resume completed Turn 1 and Turn 2, ending with `MAX_TURNS_REACHED` and a full
final summary.

| Phase | What happened |
|-------|---------------|
| Initial turn | Model explores flavone scaffolds and finds a **−9.0** nitrovinyl + carboxylate lead, but with QED 0.514 and **2 undesirable moieties** |
| Adversary 1 | Flags steric/charge risks and warns that estimated scores are untested; pushes for neutral analogs, better drug-likeness, and validation |
| Turn 1 | Model empirically checks Lipinski/SAS/NP and tests third substituents; discovers **C(=O)N at position 8** improves the lead to **−9.3** |
| Adversary 2 | Confirms position 8 is optimal but re-raises the binding-site concern and nitrovinyl liability; asks for Rosuvastatin comparison |
| Turn 2 | Model docks Rosuvastatin, confirms the molecules hit a **different (likely allosteric) pocket**, and finalizes 5 candidates |

Best molecules (verification values from `verify_results.py`; dockstring units,
more negative is better — Mac scores, see the macOS caveat below):

| # | SMILES | Score | QED | LogP | SAS | NP |
|---|-------|:---:|:---:|:---:|:---:|:---:|
| 1 (CF₃ + COO⁻ + C(=O)N @pos8) | `NC(=O)c1cccc2oc(-c3cccc(CC(=O)[O-])c3C(F)(F)F)cc(=O)c12` | **−9.10** | 0.731 | 1.87 | 3.03 | −0.00 |
| 2 (CF₃ + COO⁻ + C(=O)N @pos5) | `NC(=O)c1cccc2c(=O)cc(-c3cccc(CC(=O)[O-])c3C(F)(F)F)oc12` | −9.00 | 0.731 | 1.87 | 3.01 | −0.12 |
| 3 (SO₂NH₂ + COO⁻) | `NS(=O)(=O)c1c(CC(=O)[O-])cccc1-c1cc(=O)c2ccccc2o1` | −8.90 | 0.718 | 0.40 | 2.84 | −0.28 |
| 5 (NO₂vinyl + COO⁻ + C(=O)N @pos8) | `NC(=O)c1cccc2oc(-c3cccc(CC(=O)[O-])c3C=C[N+](=O)[O-])cc(=O)c12` | **−9.30** | 0.485 | 1.10 | 3.25 | 0.21 |

Molecule **#1** is the standout: potent (−9.1), drug-like (QED 0.731, 0 undesirable moieties, SAS 3.03), and synthetically accessible. Molecule #5 is the most potent overall (−9.3) but carries the nitrovinyl liability.

The key SAR: keep the **ortho CF₃ + carboxylate** on the pendant phenyl and add a
**carboxamide at position 8** of the flavone core for an extra H-bond to MET640.
Position 3 is sterically disfavoured. The binding pocket overlaps with
Rosuvastatin only at **ASN639**, suggesting an allosteric site rather than the
orthosteric HMGCR active site.

Result files:
- Original run: `results/deepseek-v4-pro_HMGCR_2026-06-29_10-29-38.md`
- Resumed run: `results/deepseek-v4-pro_HMGCR_2026-06-29_11-44-49.md`

Two further single-run examples from the same period — GLM-5.2
(`results/glm-5.2_HMGCR_2026-06-28_12-44-57.md`, which converged on replacing
pendant phenyls with 3-pyridinyl, −9.5 at LogP 4.44) and Kimi-k2.7-code
(`results/kimi-k2.7-code_HMGCR_2026-06-29_12-18-58.md`, which found a 2-naphthyl
scaffold at −9.4) — are kept in `results/` with their full transcripts. For
systematic comparisons use the study pipeline below rather than single runs.

### Resuming a run

Every run also writes a JSON messages sidecar next to the `.md` report (same
timestamp stem, `.json`), updated incrementally after each turn (atomically, so
a killed run still leaves a usable sidecar of the last completed turn). Use
`--resume <sidecar.json>` to pick up a stopped run from where it left off
instead of re-seeding from `adversarial_set.md`:

```bash
# resume the example run from its sidecar, for one more refinement turn
python3 -u code/molopt.py --resume results/glm-5.2_HMGCR_2026-06-28_12-44-57.json \
  --protein HMGCR --model glm-5.2 --adversary anthropic \
  --adversary-model claude-haiku-4-5-20251001 --max-turns 1
```

On resume the conversation is seeded from the sidecar (the model already knows
what it proposed and scored), context-file seeding and the initial model turn
are skipped, and refinement continues from the last assistant message. A fresh
timestamped `.md` + sidecar are written for the resumed session; the source
sidecar is never modified.

## Verifying results

`verify_results.py` parses the final model-response block from a `molopt.py`
`.md` report, extracts every RDKit-valid SMILES, and recomputes the five project
metrics by **reusing the existing helpers** (`docking_module.scoring_function`,
`MolPropOp.lipinski`, `docking_module.calculate_SAS_and_NP`). Novel molecules
are inserted into a local sqlite DB (`molecules.sqlite`), keyed by canonical
SMILES + InChIKey; molecules already present are skipped so the DB can be
incrementally populated across many runs.

```bash
# verify the most recent run (auto-picks newest results/*.md)
python3 code/verify_results.py

# verify a specific run
python3 code/verify_results.py results/glm-5.2_HMGCR_2026-06-28_12-44-57.md

# dry-run: just list the SMILES that would be extracted, no docking/DB writes
python3 code/verify_results.py results/<run>.md --dry-run

# change DB path or minimum heavy-atom filter (default 5, filters fragment noise)
python3 code/verify_results.py results/<run>.md --db molecules.sqlite --min-heavy-atoms 5
```

The protein target is read from the `.md` header (`# protein: ...`), and the
docking target is configured the same way `molopt.py` does at runtime (mutating
the shared `scoring_args` list). For a partial run whose last section is the
`# Initial model response:`, the verifier falls back to that block, so even a
killed run's initial proposals can be captured.

## The study pipeline

The benchmark compares the agentic adversarial loop against progressively
weaker controls, on both arms. Everything below exists in `code/` (docking) and,
except where noted, in `code_hl/` (HL gap). All of it writes under
`results/batches/` (the private working tree).

### 1. Agentic replicates — `run_replicates.py`

Runs `--replicates` sessions of each **adversary set** (one (proposer, adversary)
pairing) **sequentially** — scoring is CPU-bound, so no parallelism. The ten
available sets:

| set label | command | proposer (tools) | adversary (critique) |
|---|---|---|---|
| `openai_vs_anthropic` | `molopt_oa.py --start openai` | OpenAI | Anthropic |
| `anthropic_vs_openai` | `molopt_oa.py --start anthropic` | Anthropic | OpenAI |
| `gemini_vs_openai` | `molopt_oa.py --start gemini --adversary openai` | Gemini | OpenAI |
| `gemini_vs_anthropic` | `molopt_oa.py --start gemini --adversary anthropic` | Gemini | Anthropic |
| `ollama_vs_openai` | `molopt.py --adversary openai` | Ollama | OpenAI |
| `ollama_vs_anthropic` | `molopt.py --adversary anthropic` | Ollama | Anthropic |
| `openai_vs_openai` | `molopt_oa.py --start openai --adversary openai` | OpenAI | itself |
| `anthropic_vs_anthropic` | `molopt_oa.py --start anthropic --adversary anthropic` | Anthropic | itself |
| `gemini_vs_gemini` | `molopt_oa.py --start gemini --adversary gemini` | Gemini | itself |
| `ollama_vs_ollama` | `molopt.py --adversary ollama` | Ollama | itself |

`--sets` defaults to the four non-Gemini cross-provider sets. The four
`X_vs_X` sets are the **self-critique ablation**: holding the critic identity
equal to the proposer isolates how much of the loop's gain comes from the
adversary being a *different* model rather than from critique as such.

Each replicate gets its own `--results-dir` under
`results/batches/<batch_id>/<set>/rep<N>/` (one run → one `.md` + one `.json`
sidecar), and a `manifest.json` at the batch root records every job. It is
resumable: a replicate with a terminal sidecar (`Done` / `max_turns_reached`) is
skipped on re-launch, so a killed batch loses no completed work (`--force`
re-runs all). It refuses to run unless `obabel` is on PATH — i.e. the venv is
activated (see the note in Install).

```bash
source fao-env/bin/activate          # required (openbabel bindings + obabel CLI)

# quick: 1 rep of one set, see the commands only
python code/run_replicates.py --dry-run --replicates 1 --sets openai_vs_anthropic

# real batch: 3 reps of all 4 default sets. Launch detached so a long batch survives the shell:
fao-env/bin/python -c "import subprocess; subprocess.Popen(['fao-env/bin/python','code/run_replicates.py','--replicates','3'], stdout=open('run_replicates.log','ab'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)"
tail -f run_replicates.log
```

> **One writer per manifest.** Never run two `run_replicates.py` /
> `run_zero_few_shot.py` processes against the same `manifest.json` at once: the
> last writer's stale in-memory copy silently clobbers the other's entries, with
> no error.

### 2. Non-agentic baselines

- **`run_zero_few_shot.py --shot zero|few|frag`** — a *single* LLM call per
  replicate: no tools, no adversary, no refinement. `zero` names only the
  target; `few` supplies the full `adversarial_set.md` molecule/score list;
  `frag` supplies a fixed menu of base rings and functional groups to build
  from. `--models` defaults to all 12 proposers (OpenAI, Anthropic, Gemini,
  kimi-k2.6, deepseek-v4-pro, gemma4, glm-5.2, nemotron-3-nano/super/ultra,
  gpt-oss-20b/120b), `--replicates` defaults to 5. Supersedes the root
  `GPT_ANT_zero-shot.py` / `GPT_ANT_ONE_SHOT.py` prototypes.
- **`make_first_response_baseline.py --study dock|hl`** — the *first-response*
  condition: tools in turn 1, but no critique and no refinement. Rather than
  re-running anything, it mines the proposer's first response out of the
  existing agentic transcripts.
- **`run_ga_baseline.py`** — the non-LLM control: a population GA over
  `MolPropOp.py`'s base-ring vocabulary with **real docking score as the only
  fitness**, no chemical reasoning at all. `--preset 5x4|10x8` matches the
  agentic evaluation budget; `--pool frag10|full` matches the chemical space
  (`frag10` = exactly the 10 fragments frag-shot showed the LLM, for a fair
  GA-vs-frag-shot comparison; `full` = the whole ~390-item substituent pool, for
  comparison against zero-shot, which saw no menu).

### 3. Analysis

`analyze_replicates.py` reads a batch manifest, extracts the final-compound
SMILES from each completed run's last model-response block (reusing
`verify_results.py`'s extractor), recomputes the metrics via the project helpers,
and writes to `results/batches/<batch_id>/analysis/`:

- `compounds_<batch>.csv` — one row per proposed molecule, tagged with
  `set_label, replicate, proposer_model, adversary_model, protein` + the metrics.
- `summary_<batch>.csv` — per-set aggregate stats.
- `best_per_replicate_<batch>.csv` — best-scoring molecule per (set, replicate).
- `tool_usage_<batch>.csv` — actual tool calls per run (note that
  `--max-tool-calls` caps *rounds*, so call counts come from here, not the flag).
- `dock_dist_by_set.png`, `best_dock_by_replicate.png`, `qed_vs_dock.png`,
  `property_dist_by_set.png` (HL arm: `gap_dist_by_set.png`,
  `best_gap_by_replicate.png`, `qed_vs_gap.png`, `property_dist_by_set.png`).

For the docking arm each compound also gets a **`docked_in_pocket`** flag:
dockstring returning no pose for the box counts as out-of-pocket, otherwise the
pose's residue contacts are checked against the target residues named in the
system message. It is reported alongside score, because a very negative score at
a site the target doesn't use is not a hit.

```bash
python code/analyze_replicates.py --batch-dir results/batches/<batch_id>
# CPU-light check: RDKit-only metrics + all CSVs/plots, no dockstring recomputation:
python code/analyze_replicates.py --batch-dir results/batches/<batch_id> --skip-docking
```

`--skip-docking` (HL: `--skip-gaps`) leaves the score column blank and skips the
score-dependent plots; the RDKit-only metrics and their plots are still
produced. Requires `matplotlib` (see the note in Install).

Unlike `verify_results.py` (which dedups globally and skips known molecules), the
analyzer calls the extractor per-run independently, so the **same SMILES appearing
in multiple replicates is kept** — that overlap is part of the comparison.

Further analyses:

- `analyze_shot_vs_agentic_stats.py` — the headline statistics: zero-/few-/frag-shot
  vs the agentic loop vs both GA baselines. Primary tests are **replicate-level**
  with proposer as a blocking variable (compound-level rows are not independent and
  would pseudoreplicate); compound-level tests are reported only as a secondary
  lens. Needs `statsmodels` + `tabulate`.
- `analyze_fragment_usage.py` — whether frag-shot compounds actually build on the
  suggested rings/groups, not just how they score.
- `smiles_validity.py`, `smiles_list_validity.py`, `smiles_validity_clean.py`,
  `sample_list_invalid.py` — SMILES validity rates per workflow and model, across
  both arms, using `verify_results.py`'s extraction regex so the candidate set
  matches what the pipeline actually consumed.
- `statin_similarity_tanimoto.py`, `statin_pharmacophore_count_cosine.py`,
  `statin_pharmacophore_featmap_sym3d.py` — how close the docking arm's molecules
  come to the six known statins (ECFP/Tanimoto; ODDT count-cosine; 3D FeatMap).
  Note that `statin_pharmacophore_count_cosine.py` imports its pharmacophore
  helpers (`_pharm_counts_for_smiles`, `_pharm_cosine_similarity`) from
  `code/similarity_functions.py` in the separate **sim_assist** repo,
  <https://github.com/MauricioCafiero/sim_assist>, which it adds to `sys.path` at
  import time — so it needs a local checkout of that repo to run. The other two
  statin scripts are self-contained.
- `code_hl/make_summary_tables.py` — `SUMMARY_TABLES.md` for the HL arm. Every
  metric is computed **per replicate first, then averaged** (not pooled over
  compounds), with the spread given as the SD across replicates.

### 4. Figures, structures, publishing

The `make_*_grid_images.py` scripts build per-condition compound grids and
score plots; the `make_*_sdfs.py` scripts re-dock selected top compounds and
write their actual poses to SDF with score/QED tags. `publish_batches.py` then
copies the public include-list from `results/batches/` into
`results/published/` and writes `manifest.json`:

```bash
fao-env/bin/python code/publish_batches.py --dry-run
fao-env/bin/python code/publish_batches.py

# add or refresh ONE share without re-copying (or re-dating) the rest;
# merges into the existing manifest instead of rewriting it
fao-env/bin/python code/publish_batches.py --only ga_baseline --dry-run
```

## The HL-gap arm

`code_hl/` is the same pipeline against a materials-style objective: the
**HOMO–LUMO gap**, computed with **GFN2-xTB** through `tblite`
(`hl_gap_module.py`), on an RDKit ETKDGv3 + MMFF geometry. Differences from the
docking arm:

- `--method GFN2-xTB|GFN1-xTB|IPEA1-xTB` replaces `--protein`; run files are
  named `<model>_<method>_<timestamp>.md`.
- The proposer's tool is `calculate_HL_gap` instead of
  `dock_and_get_interacting_residues`; there is **no pose and no pocket**, so no
  in-pocket metric exists.
- `make_summary_tables.py` drops QED as well: QED scores drug-likeness, which is
  meaningless for a materials target, where a molecule can be an excellent
  result and a terrible drug. SAS is kept — synthetic accessibility still
  matters for something you intend to make.
- `run_hl_ollama_nothink_5x4.sh` runs the kimi `--no-think` ablation.

### ORCA cross-validation

GFN2-xTB is semi-empirical, so the arm's top compounds are re-checked with DFT.
`make_orca_validation_subset.py` takes the best molecule of every replicate from
each proposer batch, deduplicates by InChIKey, and writes per-molecule
directories containing `geom.xyz` (the *same* geometry the study's GFN2-xTB gaps
were computed on) plus an ORCA 6 single-point input (WB97M-V / def2-TZVP,
RIJCOSX, defgrid3, tightscf). `run_orca_validation.sh` runs them one at a time,
is resumable (skips any molecule whose `.out` already has a final energy), and
is meant to be launched detached. Inputs and outputs are published under
`results/published/orca_validation/`.

## Smoke-testing models

`test_models.py` is a fast standalone check (no chem-stack import) that, per
model: resolves the API name (stripped first, raw fallback), tests tool-use,
tests `think=True` + tools together, and runs one short adversary turn. Keys are
resolved the same way as `molopt.py` (CLI flags → env → `.env`).

```bash
source ~/.zshrc   # for the API keys
python3 -u code/test_models.py                       # all models in new_models_to_add.txt
python3 -u code/test_models.py --only glm-5.2:cloud  # just one
```

`_gemini_smoke.py` is the equivalent one-shot check for the Gemini actor's
function-calling path.

## Notes & caveats

- **macOS docking**: dockstring prints a `DockstringWarning` that Mac scores may
  not match the Linux baselines in the DOCKSTRING paper. Scores are usable for
  relative ranking within a run; don't compare them directly to paper baselines.
- **RDKit stderr**: invalid-SMILES `SMILES Parse Error` lines are silenced by
  default (`RDLogger.DisableLog('rdApp.*')`); failures are surfaced to the model
  as `invalid SMILES, skipped` instead. See
  [`suppressing_rdkit_smiles_errors.md`](suppressing_rdkit_smiles_errors.md) for a
  drop-in copy of that fix for other repos. `--rdkit-verbose` re-enables the log.
- **`ANTHROPIC_BASE_URL` gotcha**: the Anthropic client routes to
  `api.anthropic.com` explicitly so a locally-set `ANTHROPIC_BASE_URL` proxy
  (which 404s on `claude-*` names) is bypassed. Use `--anthropic-base-url` to
  point at your own proxy if you actually want one.
- **Gemini thought signatures**: `GeminiActor` must preserve and echo back each
  `Part.thought_signature` (opaque bytes, base64 in the JSON-safe transcript) on
  every `function_call` *and* its matching `function_response`, or Gemini 3.x
  rejects the next request with a 400. Don't strip them when editing transcripts
  or resume sidecars.
- **`--max-tool-calls` caps rounds, not calls**: the flag gates assistant
  tool-calling round-trips, and each round may batch several calls. The name is
  imprecise but the semantics are kept deliberately in both CLIs and both arms
  for cross-study comparability; read actual call counts from
  `tool_usage_<batch>.csv`.
- **Keys per shell**: each fresh shell does not auto-load `.zshrc` exports, so
  `source ~/.zshrc` (or use `.env`) before launching.

## Standalone Vina docking (`vina_dock.py`)

`code/vina_dock.py` is a **standalone** AutoDock Vina harness, deliberately
separate from the `molopt.py` / `docking_module.py` pipeline (and not wired into
the optimizer). It docks **any user-provided receptor PDB** (not just dockstring's
58 targets) against a **SMILES** ligand, using only tools already in this env:

- the **Vina 1.1.2 binary vendored inside dockstring** (called as a subprocess),
- **Open Babel** for PDB↔PDBQT conversion (receptor needs `-xr` for a rigid
  PDBQT, otherwise Vina rejects the torsion-tree records),
- **RDKit** for ligand 3D embedding,
- **scipy** (`cKDTree`) and **scikit-learn** (DBSCAN) for the blind pocket
  detector — both are hard dependencies, listed in `requirements.txt`; neither
  arrives transitively.

### Agent API (Python)

The primary entry point for use as an agent tool is the `blind_dock()` function:

```python
from vina_dock import blind_dock
report = blind_dock("my_receptor.pdb", ["c1ccc(O)cc1", "CCO"], npockets=1)
print(report)
```

`blind_dock(receptor_pdb, smiles_list, npockets=1)` detects pockets once and
reuses them for every ligand, docks each SMILES into the top `npockets`
(default 1 — the validated #1 site; raise to 3 for a safety net on a novel
receptor), and returns a multi-line report (receptor + receptor-PDBQT path +
pocket centers; per-molecule score + pocket used + pose-SDF path; overall best
molecule). The signature stays **three arguments** on purpose, with the full
implementation in the private `_blind_dock_impl`, because agents kept
hallucinating extra keyword arguments. **Per-molecule failures are caught and
reported, not raised** — one bad SMILES never aborts the batch. Only setup
failures (missing receptor, no obabel/Vina, no pockets detected) raise
`DockError`.

Persisted artefacts (next to the input PDB): `<stem>.pdbqt` (rigid receptor,
built once) and `<stem>_<i>.sdf` (top-3 poses for molecule i, from its
best-scoring pocket). Per-run intermediates go to a temp dir cleaned at the end.

### CLI

```
# explicit site
python3 code/vina_dock.py --receptor my_receptor.pdb --smiles 'c1ccc(O)cc1' \
    --center 9.25 6.17 -7.0 --size 25 25 25

# blind (binding site unknown)
python3 code/vina_dock.py --receptor my_receptor.pdb --smiles 'c1ccc(O)cc1' --blind
```

CLI failures raise `DockError`, caught at the entry point into a clean
`sys.exit("vina_dock: <msg>")`. CLI run intermediates go to
`vina_run_<timestamp>/` (gitignored).

### Blind pocket detection

`--blind` / the `blind_dock()` API scan the receptor for low-atom-density
cavities: a scipy `cKDTree` buriedness grid (atoms within an 8 Å shell), keep the
top `top_frac` (0.06) most-buried voxels, DBSCAN-cluster, and rank pockets by
`buriedness · log1p(n_voxels)` with `min_samples=25` to fragment diffuse
surface blobs. No `fpocket`/`p2rank` install needed. Validated 5/5 on the DUD-E
receptors — the known dockstring site is the **#1** detected pocket on all five
(5.4–7.5 Å from the dockstring box center), and cross-validated on SULT1A3
(PDB 2A3R): both substrate sites recovered as top-2, blind-docked dopamine
6.6 Å from the crystallographic ligand.

For **known dockstring targets**, just use `molopt.py`/dockstring directly —
`vina_dock.py` is for receptors outside dockstring's set.

## TODO / later polish

- Suppress the per-molecule dockstring `DockstringWarning` (Mac-vs-Linux) that
  floods `run.log` — add
  `warnings.filterwarnings('ignore', category=DockstringWarning)` near the
  RDKit suppress in `molopt.py` (or `docking_module.py`).
- A few `SMILES Parse Error` lines still leak to stderr per run (oddt-internal
  parse edge; `RDLogger.DisableLog('rdApp.*')` already catches most). Low volume
  (~1-3 per ~hundreds of parses), not worth fixing now but noted here.
