#!/usr/bin/env python3
"""smiles_validity.py - SMILES validity rates for all LLM workflows (docking + HLG).

Reuses verify_results.py's candidate regex and model-response block splitter
(copied verbatim so the candidate set matches the pipeline's extraction input).
For every proposer model-response block in every run .md we collect unique
candidate tokens and mark each VALID iff RDKit parses it. Rate = valid/unique
candidates, aggregated per (task, workflow, model/pair).

Run with the fao-env python (needs RDKit):
  ../../fao-env/bin/python scripts/smiles_validity.py
"""

import os
import re
import sys
import csv
import glob

from rdkit import Chem, RDLogger

RDLogger.DisableLog('rdApp.*')

BATCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'batches')

# --- copied from code/verify_results.py (candidate set must match pipeline) ---
_SMILES_PATTERN = re.compile(r'[CHONFClBrISPKacnosp0-9@+\-\[\]\(\)\/.=#$%]{5,}')
_SECTION_START_RE = re.compile(
    r'^# (Initial model response|Model response|Adversary feedback|Session end'
    r'|Resumed from sidecar|Last assistant text at resume|Trace'
    r'|protein|Adversarial Design Session)\b',
    re.M)
_MODEL_RE = re.compile(r'main model:\s*(\S+?)\s*\(')


def model_blocks(md_text):
    starts = [(m.end(),) for m in _SECTION_START_RE.finditer(md_text)
              if m.group(1) in ('Initial model response', 'Model response')]
    blocks = []
    for (start,) in starts:
        nxt = _SECTION_START_RE.search(md_text, start)
        end = nxt.start() if nxt else len(md_text)
        blocks.append(md_text[start:end].strip())
    return blocks


def run_stats(md_path):
    """Per-run candidate/valid counts, split turn 1 vs later proposer turns.

    Unique candidate tokens across all proposer blocks; a token is VALID iff
    RDKit parses it. Turn 1 = first model block (the first-response baseline
    uses exactly this text; make_first_response_baseline.py).
    """
    with open(md_path, 'r') as f:
        text = f.read()
    model = None
    for line in text.splitlines():
        m = _MODEL_RE.search(line)
        if m:
            model = m.group(1)
            break
    counts = {'t1': [0, 0], 'later': [0, 0], 'final': [0, 0]}  # [cand, valid]
    seen = set()
    blocks = model_blocks(text)
    # Chosen extraction turn = newest block with >=1 parseable candidate that
    # passes the pipeline's organic filter (mirrors extract_run_compounds'
    # newest->oldest fallback policy).
    final_idx = None
    for bi in range(len(blocks) - 1, -1, -1):
        for m in _SMILES_PATTERN.finditer(blocks[bi]):
            tok = m.group(0).strip('.')
            if len(tok) < 5:
                continue
            mol = Chem.MolFromSmiles(tok)
            if mol is not None and any(a.GetIsAromatic() or a.GetAtomicNum() == 6
                                       for a in mol.GetAtoms()):
                final_idx = bi
                break
        if final_idx is not None:
            break
    for bi, block in enumerate(blocks):
        bucket = counts['t1'] if bi == 0 else counts['later']
        for m in _SMILES_PATTERN.finditer(block):
            tok = m.group(0).strip('.')
            if len(tok) < 5:
                continue
            mol = Chem.MolFromSmiles(tok)
            if mol is None:
                key = ('bad', tok)
            else:
                key = ('ok', Chem.MolToSmiles(mol))
            if key in seen:
                continue
            seen.add(key)
            bucket[0] += 1
            if key[0] == 'ok':
                bucket[1] += 1
            if bi == final_idx:
                counts['final'][0] += 1
                if key[0] == 'ok':
                    counts['final'][1] += 1
    return model, counts


def collect(task, root, workflow, pattern):
    """Yield (task, workflow, model, set_label, md_path, n_cand, n_valid)."""
    for md in sorted(glob.glob(pattern), key=os.path.getmtime):
        parts = os.path.relpath(md, root).split(os.sep)
        if 'rep' not in ''.join(parts):
            continue
        set_label = next((p for p in parts if '_vs_' in p), '')
        model, counts = run_stats(md)
        yield task, workflow, model, set_label, md, counts


def collect_task(task, root):
    rows = []
    for wf in ('zero_shot', 'few_shot', 'frag_shot'):
        for model_dir in sorted(d for d in glob.glob(os.path.join(root, wf, '*'))
                                if os.path.isdir(d) and os.path.basename(d) != 'analysis'):
            rows += collect(task, root, wf, os.path.join(model_dir, 'rep*', '*.md'))
    # agentic pairwise runs: any top-level *_vs_* dir's rep* .md files.
    # (The first-response baseline re-analyses the same runs, turn 1 only --
    # reported here via the t1/later split, not as a separate corpus.)
    for vs_dir in sorted(glob.glob(os.path.join(root, '*_vs_*'))):
        if not os.path.isdir(vs_dir):
            continue
        wf = 'agentic_nothink' if 'nothink' in os.path.basename(vs_dir) else 'agentic'
        rows += collect(task, root, wf, os.path.join(vs_dir, '**', 'rep*', '*.md'))
    return rows


def main():
    rows = collect_task('docking', BATCHES) + collect_task('HLG', os.path.join(BATCHES, 'hl_batches'))
    out_csv = os.path.join(BATCHES, 'analysis', 'smiles_validity_runs.csv')
    with open(out_csv, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['task', 'workflow', 'model', 'set_label', 'run',
                    'cand_t1', 'valid_t1', 'cand_later', 'valid_later',
                    'cand_final', 'valid_final'])
        for task, wf, model, set_label, md, c in rows:
                w.writerow([task, wf, model, set_label, md,
                        c['t1'][0], c['t1'][1], c['later'][0], c['later'][1],
                        c['final'][0], c['final'][1]])

    # group by (task, workflow, set_label for agentic / model otherwise)
    groups = {}
    for task, wf, model, set_label, md, c in rows:
        label = set_label if wf.startswith('agentic') else (model or '?')
        key = (task, wf, label)
        g = groups.setdefault(key, {'runs': 0,
                                    'c': {'t1': 0, 'later': 0, 'final': 0},
                                    'v': {'t1': 0, 'later': 0, 'final': 0},
                                    'zero': 0})
        g['runs'] += 1
        if c['t1'][0] + c['later'][0] == 0:
            g['zero'] += 1
        for b in ('t1', 'later', 'final'):
            g['c'][b] += c[b][0]
            g['v'][b] += c[b][1]

    print(f'{"task":8} {"workflow":17} {"model/pair":42} {"runs":>4} {"noSM":>4} '
          f'{"candAll":>8} {"valAll":>7} {"rateAll":>8} {"candFin":>8} {"valFin":>7} {"rateFin":>8}')
    for key in sorted(groups):
        task, wf, label = key
        g = groups[key]
        ca = g['c']['t1'] + g['c']['later']
        va = g['v']['t1'] + g['v']['later']
        ra = f'{100 * va / ca:.1f}%' if ca else '-'
        rf = f'{100 * g["v"]["final"] / g["c"]["final"]:.1f}%' if g['c']['final'] else '-'
        print(f'{task:8} {wf:17} {label:42} {g["runs"]:>4} {g["zero"]:>4} '
              f'{ca:>8} {va:>7} {ra:>8} {g["c"]["final"]:>8} {g["v"]["final"]:>7} {rf:>8}')
    print(f'\nper-run rows: {out_csv}')


if __name__ == '__main__':
    main()