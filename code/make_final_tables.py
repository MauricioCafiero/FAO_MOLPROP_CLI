#!/usr/bin/env python3
"""make_final_tables.py - write analysis/FINAL_TABLES.md from the validity CSVs.

Sources:
  analysis/smiles_validity_clean_runs.csv  (per-run clean validity)
  <task baseline dirs>/analysis/compounds_*.csv  (delivery per replicate)

  ../../fao-env/bin/python scripts/make_final_tables.py
"""

import csv
import os
import glob
import collections

BATCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'batches')

PROTOCOLS = [('zero_shot', 'Zero-shot'), ('few_shot', 'Few-shot'),
             ('frag_shot', 'Fragment-shot'), ('first_response', 'First-response'),
             ('agentic', 'Agentic (final turn)')]

MODEL_ORDER = ['anthropic', 'openai', 'gemini', 'deepseek-v4-pro', 'kimi-k2.6',
               'gemma4', 'glm-5.2', 'gpt-oss-120b', 'gpt-oss-20b',
               'nemotron-3-nano', 'nemotron-3-super', 'nemotron-3-ultra']

# Baseline runs record model names differently per task (e.g. docking used
# provider aliases, HLG used full model ids); agentic pair labels prefix the
# provider ('ollama_', 'openai_', 'hl_'). Canonicalise everything to MODEL_ORDER.
CANON = {
    'anthropic': 'anthropic', 'claude-haiku-4-5': 'anthropic',
    'claude-haiku-4-5-20251001': 'anthropic', 'anthropic-haiku-4-5': 'anthropic',
    'openai': 'openai', 'gpt-5.2': 'openai',
    'gemini': 'gemini', 'gemini-3-flash-preview': 'gemini',
    'deepseek-v4-pro': 'deepseek-v4-pro', 'kimi-k2.6': 'kimi-k2.6',
    'gemma4': 'gemma4', 'gemma4-31b': 'gemma4', 'glm-5.2': 'glm-5.2',
    'gpt-oss-120b': 'gpt-oss-120b', 'gpt-oss:120b': 'gpt-oss-120b',
    'gpt-oss-20b': 'gpt-oss-20b', 'gpt-oss:20b': 'gpt-oss-20b',
    'nemotron-3-nano': 'nemotron-3-nano', 'nemotron-3-nano:30b': 'nemotron-3-nano',
    'nemotron-3-super': 'nemotron-3-super', 'nemotron-3-ultra': 'nemotron-3-ultra',
}


def canon_model(label):
    """Canonical model for a baseline model name or agentic pair label."""
    if '_vs_' in label:                      # agentic pair: proposer = starter
        label = label.split('_vs_')[0]
        if label.startswith('hl_'):
            label = label[3:]
        parts = label.split('_')
        if len(parts) > 1 and parts[0] in ('ollama', 'openai', 'anthropic', 'gemini'):
            label = '_'.join(parts[1:])
    return CANON.get(label, label)


def load_validity():
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    with open(os.path.join(BATCHES, 'analysis', 'smiles_validity_clean_runs.csv')) as f:
        for r in csv.DictReader(f):
            key = (r['task'], r['workflow'], canon_model(r['model/pair']))
            per[key]['c'][0] += int(r['clean_cand'])
            per[key]['c'][1] += int(r['clean_valid'])
    return per


def rate(cand, valid):
    return f'{100 * valid / cand:.1f}' if cand else '—'


def delivery_means(task, root):
    """canonical model -> {workflow: (mean per-replicate compounds, n reps)}."""
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int)))
    for wf, f in (('zero_shot', 'compounds_zero_shot.csv'),
                  ('few_shot', 'compounds_few_shot.csv'),
                  ('frag_shot', 'compounds_frag_shot.csv')):
        for p in glob.glob(os.path.join(root, wf, 'analysis', f)):
            for r in csv.DictReader(open(p)):
                label = canon_model(r['proposer_model'] or r['set_label'])
                per[label][wf][int(r['replicate'])] += 1
    out = collections.defaultdict(dict)
    for label, wfs in per.items():
        for wf, reps in wfs.items():
            vals = [reps[k] for k in sorted(reps)]
            out[label][wf] = (sum(vals) / len(vals), len(vals))
    return out


def unified_table(per):
    """12 models x 5 protocols; cell = docking% / HLG%."""
    hdr = '| Model | ' + ' | '.join(name for _, name in PROTOCOLS) + ' |'
    lines = [hdr, '|---|' + '---|' * len(PROTOCOLS)]
    for m in MODEL_ORDER:
        cells = []
        for wf, _ in PROTOCOLS:
            parts = []
            for task in ('docking', 'HLG'):
                a = per.get((task, wf, m))
                parts.append(rate(a['c'][0], a['c'][1]) if a else None)
            cells.append(' / '.join(p if p else '—' for p in parts)
                         if any(parts) else '—')
        lines.append(f'| {m} | ' + ' | '.join(cells) + ' |')
    # totals row (all models)
    cells = []
    for wf, _ in PROTOCOLS:
        parts = []
        for task in ('docking', 'HLG'):
            c = sum(x['c'][0] for k, x in per.items() if k[0] == task and k[1] == wf)
            v = sum(x['c'][1] for k, x in per.items() if k[0] == task and k[1] == wf)
            parts.append(f'**{rate(c, v)}** ({v}/{c})' if c else '—')
        cells.append(' / '.join(parts))
    lines.append('| **All models** | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def main():
    per = load_validity()
    L = []
    L.append('# Final tables: SMILES validity and delivery by model and protocol')
    L.append('')
    L.append('Clean SMILES validity over each run\'s **final response** (the proposer '
             'turn the pipeline extracts from). Candidates are tokens matching the '
             'pipeline\'s SMILES regex (`verify_results._SMILES_PATTERN`); **prose and '
             'table debris are discarded first** (words, `-----` separators, score '
             'tokens like `-12.8`, compound IDs like `SP748`, position refs like '
             '`8-pos`), then RDKit (`MolFromSmiles`) decides validity. The prose rules '
             'removed only 2 RDKit-valid tokens corpus-wide (safe). Per-run data: '
             '`analysis/smiles_validity_clean_runs.csv`.')
    L.append('')
    L.append('Model names are canonicalised across tasks (docking baselines used '
             'provider aliases `anthropic`/`openai`/`gemini`, HLG used full ids '
             '`claude-haiku-4-5-20251001`/`gpt-5.2`/`gemini-3-flash-preview`; '
             '`gpt-oss:120b` = `gpt-oss-120b`, `nemotron-3-nano:30b` = '
             '`nemotron-3-nano`). Agentic pair runs are attributed to the **starter** '
             '(proposer) model, the first name in the pair label — the adversary only '
             'critiques and never proposes. Em-dash = protocol not run for that model.')
    L.append('')
    L.append('Regenerate: `../../fao-env/bin/python scripts/smiles_validity_clean.py` '
             'then `../../fao-env/bin/python scripts/make_final_tables.py`.')
    L.append('')
    L.append('## Table 1 — Clean SMILES validity: 12 models × 5 protocols')
    L.append('')
    L.append('Each cell = **docking % / HLG (GFN2-xTB) %**. Rates are unique '
             'RDKit-parseable tokens / unique candidate tokens after prose removal. '
             '**First-response** = the study\'s first-response baseline '
             '(`make_first_response_baseline.py`): the proposer\'s turn-1 output mined '
             'from the five primary 5x4 agentic batches per arm (tools active, but no '
             'adversary critique and no refinement), all turn-1 text segments pooled. '
             '**Agentic (final turn)** = the newest proposer block with a valid '
             'organic candidate, the turn the pipeline extracts from.')
    L.append('')
    L.append(unified_table(per))
    L.append('')
    L.append('**Why agentic is not 100%:** this metric counts every candidate token '
             'the proposer *wrote* in its final response, valid or not. Delivered '
             'compounds are 100% valid by construction (the extractor only keeps '
             'RDKit-parseable molecules, and agentic sessions tool-check candidates '
             'during the session). The gap is (a) tokens the model typed in prose or '
             'in the forced text-only summary at the turn cap, which never went '
             'through a tool call, and (b) a few genuinely broken SMILES. Raw '
             '(unfiltered) rates, which count prose as invalid candidates, are in '
             'the per-run CSV.')
    L.append('')
    L.append('## Table 2 — Inference hyperparameters per model (12 models)')
    L.append('')
    L.append('As set in `code/molopt.py` / `code/molopt_oa.py` (agentic sessions), '
             '`code/run_zero_few_shot.py` (baselines), and the `results/batches/scripts/*.sh` '
             'launchers. Nothing sampling-related is set explicitly in our code except '
             'Anthropic `max_tokens`; cells state what our code passes, then the '
             'effective provider default. Session shape: `5x4` = 5 replicates x 4 '
             'adversary-refinement turns, 4 tool-calls/turn; `10x8` = 3 replicates '
             'x 10 turns, 8 tool-calls/turn.')
    L.append('')
    L.append('| Model | Endpoint | Temperature | top_p / top_k | Think (agentic) | Think (baselines) | Max output tokens |')
    L.append('|---|---|---|---|---|---|---|')
    CW = ('anthropic', 'openai', 'gemini')
    OL = ('deepseek-v4-pro', 'kimi-k2.6', 'gemma4', 'glm-5.2',
          'gpt-oss-120b', 'gpt-oss-20b', 'nemotron-3-nano',
          'nemotron-3-super', 'nemotron-3-ultra')
    agentic_think = {'anthropic': 'no extended thinking (param omitted)',
                     'openai': '`reasoning_effort` **none** (gpt-5.2 default; not set)',
                     'gemini': 'dynamic thinking, API default (cannot be fully disabled on Flash)',
                     'deepseek-v4-pro': '`think=True` (default)',
                     'kimi-k2.6': '`think=True` (no-think ablation ran `think=False`)'}
    baseline_think = {'anthropic': 'n/a (no extended thinking)',
                      'openai': '`reasoning_effort` **none** (default)',
                      'gemini': 'dynamic thinking, API default',
                      'deepseek-v4-pro': '`think=True` (not in `NO_THINK_LABELS`)',
                      'kimi-k2.6': '`think=False` (`NO_THINK_LABELS`)'}
    for m in MODEL_ORDER:
        if m == 'anthropic':
            ep, temp, tpk, mx = ('Anthropic Messages API (`api.anthropic.com`)',
                                 '1.0 (API default; not set)',
                                 '1 / unset (no nucleus or top-k truncation unless passed)',
                                 '4096 explicit')
        elif m == 'openai':
            ep, temp, tpk, mx = ('OpenAI Chat Completions (`api.openai.com`)',
                                 '1.0 (fixed for GPT-5-family reasoning models)',
                                 '1 / **no top_k parameter exists** in the API',
                                 'not set (context-window bound)')
        elif m == 'gemini':
            ep, temp, tpk, mx = ('`google-genai` `generate_content`',
                                 '1.0 (API default; Google recommends keeping it)',
                                 'model-internal defaults, applied (values unpublished for Gemini 3.x; our code sets none)',
                                 'not set (context-window bound)')
        else:
            ep, temp, tpk, mx = ('`ollama.chat` via `https://ollama.com` (cloud)',
                                 '0.8 (Ollama `DefaultOptions` default; no `options` dict passed)',
                                 '0.9 / 40 (Ollama defaults; repeat_penalty 1.1, random seed)',
                                 '`num_predict` -1 (unlimited)')
        at = agentic_think.get(m, '— (agentic not run)')
        bt = baseline_think.get(m, '`think=False` (`NO_THINK_LABELS`)')
        L.append(f'| {m} | {ep} | {temp} | {tpk} | {at} | {bt} | {mx} |')
    L.append('')
    L.append('Cross-cutting settings: retry/timeout — SDK `max_retries=0` with a manual '
             'retry loop (`2s*attempt`) and 120 s client/API timeout (Gemini adds a '
             '120 s HTTP option); context window — Anthropic 200K, others provider '
             'default (`num_ctx` not set for Ollama; server default 4096 in current '
             'releases); tool calls capped per turn (4 for 5x4, 8 for 10x8); '
             'text-only summary forced at the turn cap. Adversary critique always '
             'runs `think=False` / no extended thinking. Cloud-served Ollama models '
             'may carry per-model Modelfile parameter overrides that take precedence.')
    L.append('')
    L.append('Default-value notes (verified 2026-09 against provider docs): Anthropic '
             'Messages API temperature default 1.0 and `max_tokens` required; OpenAI '
             'GPT-5-series temperature fixed at 1.0 and gpt-5.2 `reasoning_effort` '
             'defaults to `none`; Gemini 3.x temperature default 1.0 with dynamic '
             'thinking by default; Ollama `DefaultOptions()` temperature 0.8, top_k 40, '
             'top_p 0.9, `num_predict` -1, `num_ctx` server/env default (4096 recent '
             'releases).')
    L.append('')
    L.append('## Table 3 — Baseline delivery rate (mean extracted compounds per replicate)')
    L.append('')
    L.append('Baselines were asked for up to five molecules per run; this is what '
             'survived extraction (RDKit-parseable, min heavy atoms, deduped). All '
             'delivered compounds are 100% valid by construction — the gap to the '
             'requested five is invalid emitted SMILES (Table 1), models emitting '
             'fewer than five, and occasional extraction misses (e.g. anthropic '
             'zero-shot rep4: 5 valid in raw response, 0 extracted).')
    L.append('')
    L.append('| Model | Docking zero | Docking few | Docking frag | HLG zero | HLG few | HLG frag |')
    L.append('|---|---|---|---|---|---|---|')
    d = delivery_means('docking', BATCHES)
    h = delivery_means('HLG', os.path.join(BATCHES, 'hl_batches'))
    for m in MODEL_ORDER:
        def cell(src, w):
            if m in src and w in src[m]:
                mean, n = src[m][w]
                return f'{mean:.1f} (n={n})'
            return '—'
        L.append(f'| {m} | ' + ' | '.join(cell(d, w) for w in ('zero_shot', 'few_shot', 'frag_shot'))
                 + ' | ' + ' | '.join(cell(h, w) for w in ('zero_shot', 'few_shot', 'frag_shot')) + ' |')
    L.append('')
    L.append('## Notes and caveats')
    L.append('')
    L.append('- **Validity** here = RDKit parseability of unique candidate tokens in '
             'the final proposer response, after deterministic prose removal. It is '
             'a lower bound on "well-formed intent": a handful of genuine SMILES may '
             'still be caught by the prose rules, and tokens the regex missed entirely '
             'are not counted.')
    L.append('- **Delivered compounds** (Tables in the `compounds_*.csv` files) are '
             '100% RDKit-valid by construction for every workflow; the extractor '
             'filters invalid SMILES. Agentic runs additionally self-filter via tool '
             'use during the session.')
    L.append('- **First-response** covers the five models that ran primary agentic '
             'batches (anthropic, openai, gemini, kimi-k2.6, deepseek-v4-pro); '
             'gemma4 and the other Ollama models have no agentic sessions, hence no '
             'first-response or agentic cells. The kimi no-think *ablation* (1 HLG '
             'run, 9 tokens, 100% valid) is deliberately not a column: small-n '
             'ablation, not a study protocol.')
    L.append('- Small-n cells are indicative only. Baselines had 5 replicates per '
             'model per task (4 where one replicate failed to run).')
    L.append('- Agentic "final turn" = the newest proposer block yielding >=1 valid '
             'organic candidate, the same turn `analyze_replicates.py` extracts from.')

    out = os.path.join(BATCHES, 'analysis', 'FINAL_TABLES.md')
    with open(out, 'w') as f:
        f.write('\n'.join(L) + '\n')
    print(f'wrote {out}')


if __name__ == '__main__':
    main()