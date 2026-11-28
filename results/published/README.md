# Published raw data — LLM molecular design study (HMGCR docking + HOMO–LUMO gap)

This directory is the **public raw-data share** of the FragGrow / FAO_MOLPROP_CLI
study comparing LLM baselines against agentic adversarial workflows on two tasks:

- **Docking**: molecular design against HMGCR, scored with Vina (via dockstring)
  plus a pocket-contact check.
- **HLG**: HOMO–LUMO gap design, scored with GFN2-xTB (via tblite).

Models: three closed-weight APIs (OpenAI gpt-5.2, Anthropic claude-haiku-4.5,
Gemini gemini-3-flash-preview) and nine open-weight models served via Ollama
cloud (kimi-k2.6, deepseek-v4-pro, gemma4, glm-5.2, nemotron-3-nano/super/ultra,
gpt-oss-20b/120b). Protocols: zero-shot, few-shot, fragment-shot, first-response
(turn-1 mined baseline), and agentic adversarial sessions (5x4 = 5 replicates ×
4 critique turns, 10x8 = 3 replicates × 10 turns; also a kimi no-think ablation
for HLG).

## Layout

| Directory | Contents |
|---|---|
| `transcripts/` | Raw session transcripts (`.md`, plus `.json` sidecars) per replicate — every proposer turn, adversary critique, and tool call. `hl_*` = HOMO–LUMO arm; the rest are docking. |
| `compounds/` | Scored per-compound records: `compounds_*.csv` (one row per extracted molecule with scores), `summary_*.csv`, `best_per_replicate_*.csv`, `tool_usage_*.csv`. Includes the non-LLM GA baseline under `ga_baseline/` (docking) and `hl_ga_baseline/` (HLG). |
| `structures/` | SDF files incl. `first_response_5x4/` top-binder structures. |
| `images/`, `hl_images/` | Grid figures / score plots for the docking and HLG arms. |
| `orca_validation/` | ORCA single-point validation inputs/outputs for top HLG binders (agentic 5x4 top compounds and a naphthalene reference), including `.gbw`, `.densities` intermediates. |
| `manifest.json` | Every published file: source path in the working batches tree, sha256, size. |

The GA baseline (`code/run_ga_baseline.py`) is published under
`compounds/ga_baseline/` and `compounds/hl_ga_baseline/`, split by substituent
pool: `5x4/` is the pool-matched `frag10` run (the 10 fragments frag-shot showed
the LLM) and `5x4_full/` the full ~390-item pool. Each carries
`compounds_ga_*.csv` (final scored molecules) and `ga_eval_log_ga_*.csv` (every
molecule the search evaluated, generation by generation); the docking arm also
has the GA's run log.

First-response baseline compounds are under `compounds/first_response_5x4/`
(docking) and `compounds/hl_first_response_5x4/` (HLG) — turn-1 proposer output
mined from the five primary 5x4 agentic batches per arm
(`code/make_first_response_baseline.py`).

## Provenance and regeneration

All files are copied verbatim from the study's working tree (`results/batches`,
maintained in a separate private repository, `fao_batches`) by
`code/publish_batches.py`, which also writes `manifest.json`:

```sh
fao-env/bin/python code/publish_batches.py            # refresh the copy
fao-env/bin/python code/publish_batches.py --dry-run
```

The **derived analyses** (SMILES-validity tables, statin-similarity studies,
summary tables, protocol comparisons) and their generator scripts are maintained
in the private batches repository and are not part of this share. The analysis
scripts themselves are tracked in this repo under `code/`.

## Pipeline code

`code/` — docking arm (session runner `molopt.py`/`molopt_oa.py`, scoring
`docking_module.py`, analysis `analyze_replicates.py`, extraction
`verify_results.py`, baselines `run_zero_few_shot.py`,
`make_first_response_baseline.py`).

`code_hl/` — HLG arm (GFN2-xTB/tblite via `hl_gap_module.py`, ORCA validation
`run_orca_validation.sh` + `make_orca_validation_subset.py`).

## Notes

- Transcripts are verbatim model outputs; they contain SMILES that failed
  RDKit parsing and prose fragments. Validity analyses (in the private repo)
  apply prose filtering before RDKit checks — do not read transcript tokens as
  validated structures.
- All compounds in the `compounds_*.csv` files passed the canonical extractor
  (RDKit-parseable, ≥5 heavy atoms, organic, canonical-SMILES deduped).