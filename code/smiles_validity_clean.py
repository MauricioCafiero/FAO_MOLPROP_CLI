#!/usr/bin/env python3
"""smiles_validity_clean.py - clean SMILES validity over final responses.

Pipeline (per run, chosen extraction turn = newest proposer block with a
valid organic candidate, same policy as analyze_replicates.py):
  1. Collect every token matching the pipeline's SMILES regex.
  2. DISCARD PROSE FIRST, before any RDKit call:
       - pure-lowercase words / hyphen compounds ('polar', 'a-car', 'onors/acc')
       - capitalized words with no structure chars ('Polar', 'Isoprop')
       - punctuation-dominant tokens (markdown '-----' separators)
       - numeric / score tokens ('-12.8', '(-8.3)')
       - compound-ID tokens ('SP748', 'SN639', 'al683')
       - tokens starting with '-' or '(' or ending with '/'
  3. RDKit validity on the survivors.

Reports both rates (raw and prose-cleaned) plus how many RDKit-valid tokens
the prose rules removed (safety check) and the top discarded tokens.

  ../../fao-env/bin/python scripts/smiles_validity_clean.py
"""

import re
import os
import glob
import csv
import collections

from rdkit import Chem, RDLogger

RDLogger.DisableLog('rdApp.*')

BATCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'batches')

_SMILES_PATTERN = re.compile(r'[CHONFClBrISPKacnosp0-9@+\-\[\]\(\)\/.=#$%]{5,}')
_SECTION_START_RE = re.compile(
    r'^# (Initial model response|Model response|Adversary feedback|Session end'
    r'|Resumed from sidecar|Last assistant text at resume|Trace'
    r'|protein|Adversarial Design Session)\b', re.M)

_STRUCT = re.compile(r'[0-9()\[\]=#@/\\+]')     # ring/branch/bond/stereo markers
_LOWER_WORD = re.compile(r'^[a-z]+(?:[-/][a-z]+)*$')
_CAP_WORD = re.compile(r'^[A-Z][a-z]+(?:[-/][a-z]+)*$')
_ID_LIKE = re.compile(r'^[A-Za-z]+\d+\)?$')
_NUMERIC = re.compile(r'^[\(\-]?\d+(?:\.\d+)?\)?$')
_POS_REF = re.compile(r'^\d{1,2}-[a-z]{2,5}$')   # 8-pos, 4-car, 7-pos


def is_prose(t):
    """Pre-RDKit prose/debris filter (t already stripped of leading/trailing '.')."""
    if not _STRUCT.search(t):                      # no ring/branch/bond marker at all
        return True
    if t[0] in '-(':                               # scores, (-8.3), (o-F), -scor
        return True
    if t.endswith('/'):                            # 'SP671/' column bleed
        return True
    if _LOWER_WORD.match(t) or _CAP_WORD.match(t):  # polar, Isoprop, para-Cl
        return True
    if _ID_LIKE.match(t):                          # SP748, SN639, 'SP748)'
        return True
    if _NUMERIC.match(t):                          # -12.8, (-8.3)
        return True
    if _POS_REF.match(t):                          # 8-pos, 4-car
        return True
    if t.endswith(')') and not _STRUCT.search(t[:-1]):  # 'COOH)' paren bleed
        return True
    parts = t.split('-')                           # 'n-4-on' style fragments
    if len(parts) > 1 and all(p.isdigit() or (p.isalpha() and p.islower()
                                               and len(p) <= 3) for p in parts):
        return True
    if sum(c in '-=' for c in t) >= 0.6 * len(t):  # '-----' table separators
        return True
    return False


def model_blocks(text):
    starts = [m.end() for m in _SECTION_START_RE.finditer(text)
              if m.group(1) in ('Initial model response', 'Model response')]
    out = []
    for st in starts:
        nxt = _SECTION_START_RE.search(text, st)
        out.append(text[st:(nxt.start() if nxt else len(text))].strip())
    return out


def chosen_turn(blocks):
    """Newest block with >=1 valid organic candidate (analyze_replicates policy)."""
    for bi in range(len(blocks) - 1, -1, -1):
        for m in _SMILES_PATTERN.finditer(blocks[bi]):
            mol = Chem.MolFromSmiles(m.group(0).strip('.'))
            if mol and any(a.GetIsAromatic() or a.GetAtomicNum() == 6
                           for a in mol.GetAtoms()):
                return bi
    return None


def run(md_path):
    """(n_raw, valid_raw, n_clean, valid_clean, n_prose_removed_valid, discarded)."""
    text = open(md_path).read()
    blocks = model_blocks(text)
    fin = chosen_turn(blocks)
    if fin is None:
        return (0, 0, 0, 0, 0, {})
    seen = set()
    stats = {'raw': [0, 0], 'clean': [0, 0], 'prose_removed_valid': 0}
    discarded = collections.Counter()
    for m in _SMILES_PATTERN.finditer(blocks[fin]):
        t = m.group(0).strip('.')
        if len(t) < 5:
            continue
        mol = Chem.MolFromSmiles(t)
        key = ('ok', Chem.MolToSmiles(mol)) if mol else ('bad', t)
        if key in seen:
            continue
        seen.add(key)
        stats['raw'][0] += 1
        stats['raw'][1] += 1 if mol else 0
        if is_prose(t):
            discarded[t] += 1
            if mol:
                stats['prose_removed_valid'] += 1
            continue
        stats['clean'][0] += 1
        stats['clean'][1] += 1 if mol else 0
    return (*stats['raw'], *stats['clean'], stats['prose_removed_valid'], dict(discarded))


def blocks_before_adversary(text):
    """Model text segments in turn 1 (everything before '# Adversary feedback')."""
    m = _SECTION_START_RE.search(text)
    while m and m.group(1) != 'Adversary feedback':
        m = _SECTION_START_RE.search(text, m.start() + 1)
    return model_blocks(text[:m.start()]) if m else model_blocks(text)


def run_first(md_path):
    """First-response protocol: clean validity over ALL turn-1 text segments."""
    text = open(md_path).read()
    seen = set()
    stats = {'raw': [0, 0], 'clean': [0, 0], 'prose_removed_valid': 0}
    discarded = collections.Counter()
    for blk in blocks_before_adversary(text):
        for m in _SMILES_PATTERN.finditer(blk):
            t = m.group(0).strip('.')
            if len(t) < 5:
                continue
            mol = Chem.MolFromSmiles(t)
            key = ('ok', Chem.MolToSmiles(mol)) if mol else ('bad', t)
            if key in seen:
                continue
            seen.add(key)
            stats['raw'][0] += 1
            stats['raw'][1] += 1 if mol else 0
            if is_prose(t):
                discarded[t] += 1
                if mol:
                    stats['prose_removed_valid'] += 1
                continue
            stats['clean'][0] += 1
            stats['clean'][1] += 1 if mol else 0
    return (*stats['raw'], *stats['clean'], stats['prose_removed_valid'], dict(discarded))


# Source batches of the first-response baseline (make_first_response_baseline.py):
# docking = cross-critic 5x4 batches, HLG = self-critic 5x4 batches.
FR_BATCHES = {
    'docking': {'openai_gpt-5.2_vs_anthropic_5x4',
                'anthropic-haiku-4-5_vs_openai_5x4',
                'gemini-3-flash-preview_vs_openai_5x4',
                'ollama_kimi-k2.6_vs_openai_5x4',
                'ollama_deepseek-v4-pro_vs_openai_5x4'},
    'HLG': {'hl_gpt-5.2_vs_gpt-5.2_5x4',
            'hl_claude-haiku-4-5_vs_claude-haiku-4-5_5x4',
            'hl_gemini-3-flash-preview_vs_gemini_5x4',
            'hl_kimi-k2.6_vs_kimi-k2.6_5x4',
            'hl_deepseek-v4-pro_vs_deepseek-v4-pro_5x4'},
}


def collect_task(task, root):
    rows = []
    for wf in ('zero_shot', 'few_shot', 'frag_shot'):
        for d in sorted(glob.glob(os.path.join(root, wf, '*'))):
            if not os.path.isdir(d) or os.path.basename(d) == 'analysis':
                continue
            for md in sorted(glob.glob(os.path.join(d, 'rep*', '*.md'))):
                rows.append((task, wf, os.path.basename(d), md, run(md)))
    for vs_dir in sorted(glob.glob(os.path.join(root, '*_vs_*'))):
        if not os.path.isdir(vs_dir):
            continue
        wf = 'agentic_nothink' if 'nothink' in os.path.basename(vs_dir) else 'agentic'
        for md in sorted(glob.glob(os.path.join(vs_dir, '**', 'rep*', '*.md'), recursive=True)):
            rows.append((task, wf, os.path.basename(vs_dir), md, run(md)))
            if os.path.basename(vs_dir) in FR_BATCHES[task]:
                rows.append((task, 'first_response', os.path.basename(vs_dir), md,
                             run_first(md)))
    return rows


def main():
    rows = collect_task('docking', BATCHES) + \
        collect_task('HLG', os.path.join(BATCHES, 'hl_batches'))
    out_csv = os.path.join(BATCHES, 'analysis', 'smiles_validity_clean_runs.csv')
    with open(out_csv, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['task', 'workflow', 'model/pair', 'run',
                    'raw_cand', 'raw_valid', 'clean_cand', 'clean_valid',
                    'prose_removed_valid'])
        for task, wf, label, md, r in rows:
            w.writerow([task, wf, label, md] + list(r[:5]))

    agg = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
    agg_model = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
    for task, wf, label, md, r in rows:
        for dst, key in ((agg, (task, wf)), (agg_model, (task, wf, label))):
            a = dst[key]
            a[0] += r[0]; a[1] += r[1]; a[2] += r[2]; a[3] += r[3]; a[4] += r[4]

    def print_table(groups, header_label):
        print(f'{"task":8} {"workflow":17} {header_label:44} {"clnCand":>8} {"clnValid":>9} {"cleanRate":>10}')
        for k in sorted(groups):
            a = groups[k]
            cr = f'{100 * a[3] / a[2]:.1f}%' if a[2] else '-'
            print(f'{k[0]:8} {k[1]:17} {k[2] if len(k) > 2 else "ALL":44} {a[2]:>8} {a[3]:>9} {cr:>10}')

    print_table(agg, 'ALL')
    print()
    print_table(agg_model, 'model/pair')
    print(f'(workflow-level: rawCand/rawRate in CSV; clnCand/clnValid/cleanRate shown)')

    discarded = collections.Counter()
    for _, _, _, _, r in rows:
        for t, n in r[5].items():
            discarded[t] += n
    print('\ntop discarded (prose) tokens:')
    for t, n in discarded.most_common(15):
        print(f'  {n:3}x {t}')
    print(f'\nper-run rows: {out_csv}')


if __name__ == '__main__':
    main()