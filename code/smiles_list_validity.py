#!/usr/bin/env python3
"""smiles_list_validity.py - intended-design-list validity for LLM workflows.

Restricts candidates to design-list lines (bullets / numbered items / table
rows / backticked tokens), excluding prose. Reports listed vs RDKit-valid
counts over the whole run ('all') and for the chosen extraction turn
('final', the turn analyze_replicates.py extracts from).

  ../../fao-env/bin/python scripts/smiles_list_validity.py
"""

import re
import os
import glob
import collections
import csv

from rdkit import Chem, RDLogger

RDLogger.DisableLog('rdApp.*')

BATCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'batches')

_SMILES_PATTERN = re.compile(r'[CHONFClBrISPKacnosp0-9@+\-\[\]\(\)\/.=#$%]{5,}')
_SECTION_START_RE = re.compile(
    r'^# (Initial model response|Model response|Adversary feedback|Session end'
    r'|Resumed from sidecar|Last assistant text at resume|Trace'
    r'|protein|Adversarial Design Session)\b', re.M)
_TICK = re.compile(r'`([^`]+)`')
_LIST = re.compile(r'^\s*(?:[-*•]|\d+[.)])\s+|^\s*\|')
_ROW = re.compile(r'\|.*\|')


def model_blocks(text):
    starts = [m.end() for m in _SECTION_START_RE.finditer(text)
              if m.group(1) in ('Initial model response', 'Model response')]
    out = []
    for st in starts:
        nxt = _SECTION_START_RE.search(text, st)
        out.append(text[st:(nxt.start() if nxt else len(text))].strip())
    return out


def listed_tokens(block):
    """Candidate tokens from design-list lines only."""
    toks = []
    for line in block.splitlines():
        st = line.strip()
        on_list = bool(_LIST.match(st)) or bool(_ROW.search(st))
        if not on_list and '`' not in st:
            continue
        segs = _TICK.findall(st) if '`' in st else ([st] if on_list else [])
        for seg in segs:
            for m in _SMILES_PATTERN.finditer(seg):
                t = m.group(0).strip('.')
                if len(t) >= 5:
                    toks.append(t)
    return toks


def run(md_path):
    text = open(md_path).read()
    blocks = model_blocks(text)
    fin = None  # chosen extraction turn: newest block with a valid organic candidate
    for bi in range(len(blocks) - 1, -1, -1):
        for m in _SMILES_PATTERN.finditer(blocks[bi]):
            mol = Chem.MolFromSmiles(m.group(0).strip('.'))
            if mol and any(a.GetIsAromatic() or a.GetAtomicNum() == 6 for a in mol.GetAtoms()):
                fin = bi
                break
        if fin is not None:
            break
    seen = set()
    res = collections.defaultdict(lambda: [0, 0])
    for bi, blk in enumerate(blocks):
        for t in listed_tokens(blk):
            mol = Chem.MolFromSmiles(t)
            key = ('ok', Chem.MolToSmiles(mol)) if mol else ('bad', t)
            if key in seen:
                continue
            seen.add(key)
            res['all'][0] += 1
            res['all'][1] += 1 if mol else 0
            if bi == fin:
                res['final'][0] += 1
                res['final'][1] += 1 if mol else 0
    return res


def collect_task(task, root):
    for wf in ('zero_shot', 'few_shot', 'frag_shot'):
        for d in sorted(glob.glob(os.path.join(root, wf, '*'))):
            if not os.path.isdir(d) or os.path.basename(d) == 'analysis':
                continue
            for md in sorted(glob.glob(os.path.join(d, 'rep*', '*.md'))):
                yield task, wf, os.path.basename(d), md, run(md)
    for vs_dir in sorted(glob.glob(os.path.join(root, '*_vs_*'))):
        if not os.path.isdir(vs_dir):
            continue
        wf = 'agentic_nothink' if 'nothink' in os.path.basename(vs_dir) else 'agentic'
        for md in sorted(glob.glob(os.path.join(vs_dir, '**', 'rep*', '*.md'), recursive=True)):
            yield task, wf, os.path.basename(vs_dir), md, run(md)


def main():
    rows = list(collect_task('docking', BATCHES)) + \
        list(collect_task('HLG', os.path.join(BATCHES, 'hl_batches')))
    out_csv = os.path.join(BATCHES, 'analysis', 'smiles_list_validity_runs.csv')
    with open(out_csv, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['task', 'workflow', 'model/pair', 'run',
                    'listed_all', 'valid_all', 'listed_final', 'valid_final'])
        for task, wf, label, md, r in rows:
            w.writerow([task, wf, label, md,
                        r['all'][0], r['all'][1],
                        r['final'][0], r['final'][1]])

    agg = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    for task, wf, label, md, r in rows:
        for b in ('all', 'final'):
            agg[(task, wf)][b][0] += r[b][0]
            agg[(task, wf)][b][1] += r[b][1]

    print(f'{"task":8} {"workflow":17} {"listedAll":>9} {"validAll":>9} {"rateAll":>8} '
          f'{"listedFin":>10} {"validFin":>9} {"rateFin":>8}')
    for k in sorted(agg):
        a = agg[k]
        ac, av = a['all']
        fc, fv = a['final']
        ra = f'{100 * av / ac:.1f}%' if ac else '-'
        rf = f'{100 * fv / fc:.1f}%' if fc else '-'
        print(f'{k[0]:8} {k[1]:17} {ac:>9} {av:>9} {ra:>8} {fc:>10} {fv:>9} {rf:>8}')
    print(f'\nper-run rows: {out_csv}')


if __name__ == '__main__':
    main()