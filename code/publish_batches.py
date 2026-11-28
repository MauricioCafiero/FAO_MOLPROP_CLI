#!/usr/bin/env python3
"""publish_batches.py - copy the public share of the batches study into the main repo.

The raw run data (transcripts, scored per-compound CSVs, structures, images,
ORCA validation) is published to `results/published/` in this (main) repo; all
derived analysis (validity tables, FINAL_TABLES.md, statin similarity studies)
and their generator scripts stay in the private `results/batches` repo
(`fao_batches`). This script is the one-way sync: it copies an explicit
include-list from `results/batches` into `results/published/`, never deletes
there, and writes `results/published/manifest.json` recording where every file
came from and its checksum.

  fao-env/bin/python code/publish_batches.py          # refresh the copy
  fao-env/bin/python code/publish_batches.py --dry-run
"""

import argparse
import hashlib
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BATCHES = os.path.join(ROOT, 'results', 'batches')
OUT = os.path.join(ROOT, 'results', 'published')

# (source relative to results/batches, destination relative to results/published)
COPY_ITEMS = [
    # raw session transcripts (per replicate)
    ('zero_shot', 'transcripts/zero_shot'),
    ('few_shot', 'transcripts/few_shot'),
    ('frag_shot', 'transcripts/frag_shot'),
    ('anthropic-haiku-4-5_vs_anthropic_5x4', 'transcripts/anthropic-haiku-4-5_vs_anthropic_5x4'),
    ('anthropic-haiku-4-5_vs_openai_5x4', 'transcripts/anthropic-haiku-4-5_vs_openai_5x4'),
    ('anthropic-haiku-4-5_vs_openai_10x8', 'transcripts/anthropic-haiku-4-5_vs_openai_10x8'),
    ('gemini-3-flash-preview_vs_gemini_5x4', 'transcripts/gemini-3-flash-preview_vs_gemini_5x4'),
    ('gemini-3-flash-preview_vs_openai_5x4', 'transcripts/gemini-3-flash-preview_vs_openai_5x4'),
    ('gemini-3-flash-preview_vs_openai_10x8', 'transcripts/gemini-3-flash-preview_vs_openai_10x8'),
    ('ollama_deepseek-v4-pro_vs_openai_5x4', 'transcripts/ollama_deepseek-v4-pro_vs_openai_5x4'),
    ('ollama_deepseek-v4-pro_vs_openai_10x8', 'transcripts/ollama_deepseek-v4-pro_vs_openai_10x8'),
    ('ollama_kimi-k2.6_vs_ollama_5x4', 'transcripts/ollama_kimi-k2.6_vs_ollama_5x4'),
    ('ollama_kimi-k2.6_vs_openai_5x4', 'transcripts/ollama_kimi-k2.6_vs_openai_5x4'),
    ('ollama_kimi-k2.6_vs_openai_10x8', 'transcripts/ollama_kimi-k2.6_vs_openai_10x8'),
    ('openai_gpt-5.2_vs_anthropic_5x4', 'transcripts/openai_gpt-5.2_vs_anthropic_5x4'),
    ('openai_gpt-5.2_vs_anthropic_10x8', 'transcripts/openai_gpt-5.2_vs_anthropic_10x8'),
    ('openai_gpt-5.2_vs_openai_5x4', 'transcripts/openai_gpt-5.2_vs_openai_5x4'),
    ('hl_batches/zero_shot', 'transcripts/hl_zero_shot'),
    ('hl_batches/few_shot', 'transcripts/hl_few_shot'),
    ('hl_batches/frag_shot', 'transcripts/hl_frag_shot'),
    ('hl_batches/hl_claude-haiku-4-5_vs_claude-haiku-4-5_5x4',
     'transcripts/hl_claude-haiku-4-5_vs_claude-haiku-4-5_5x4'),
    ('hl_batches/hl_deepseek-v4-pro_vs_deepseek-v4-pro_5x4',
     'transcripts/hl_deepseek-v4-pro_vs_deepseek-v4-pro_5x4'),
    ('hl_batches/hl_gemini-3-flash-preview_vs_gemini_5x4',
     'transcripts/hl_gemini-3-flash-preview_vs_gemini_5x4'),
    ('hl_batches/hl_gemma4-31b_vs_gemma4_5x4',
     'transcripts/hl_gemma4-31b_vs_gemma4_5x4'),
    ('hl_batches/hl_gpt-5.2_vs_gpt-5.2_5x4', 'transcripts/hl_gpt-5.2_vs_gpt-5.2_5x4'),
    ('hl_batches/hl_kimi-k2.6_vs_kimi-k2.6_5x4', 'transcripts/hl_kimi-k2.6_vs_kimi-k2.6_5x4'),
    ('hl_batches/hl_kimi-k2.6_vs_kimi-k2.6_5x4_nothink',
     'transcripts/hl_kimi-k2.6_vs_kimi-k2.6_5x4_nothink'),
    # scored per-compound records (raw extraction outputs, not derived stats)
    ('anthropic/analysis', 'compounds/zero_shot/anthropic'),
    ('deepseek-v4-pro/analysis', 'compounds/zero_shot/deepseek-v4-pro'),
    ('first_response_5x4/analysis', 'compounds/first_response_5x4'),
    ('hl_batches/first_response_5x4/analysis', 'compounds/hl_first_response_5x4'),
    # GA (non-LLM) baseline: scored compounds + the full evaluation log of every
    # molecule the search scored, for both pools (frag10 = '5x4', full = '5x4_full')
    # and both arms. Published for the same reason as the LLM conditions -- the GA
    # is a control the paper's argument rests on, so its raw data is inspectable.
    ('ga_baseline', 'compounds/ga_baseline'),
    ('hl_batches/ga_baseline', 'compounds/hl_ga_baseline'),
]

# Whole-directory shares (figures, structures, DFT validation).
WHOLE_DIR_ITEMS = [
    ('images', 'images'),
    ('hl_batches/images', 'hl_images'),
    ('sdf', 'structures'),
    ('hl_batches/orca_validation', 'orca_validation'),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def copy_tree(src, dst, manifest, dry):
    for dirpath, _dirnames, filenames in os.walk(src):
        for fn in filenames:
            s = os.path.join(dirpath, fn)
            rel = os.path.relpath(s, src)
            d = os.path.join(OUT, dst, rel)
            if dry:
                manifest[os.path.relpath(d, OUT)] = {'source': os.path.relpath(s, BATCHES)}
                continue
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)
            manifest[os.path.relpath(d, OUT)] = {
                'source': os.path.relpath(s, BATCHES),
                'sha256': sha256(s),
                'bytes': os.path.getsize(s),
            }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--only', default=None, metavar='SUBSTR',
                    help='Publish only the items whose SOURCE path contains SUBSTR, and MERGE '
                         'them into the existing manifest instead of rewriting it. Use this to '
                         'add one share without re-copying (or re-dating) everything else.')
    args = ap.parse_args()
    dry, only = args.dry_run, args.only
    manifest = {}
    items = [(s, d) for s, d in COPY_ITEMS if only is None or only in s]
    whole = [(s, d) for s, d in WHOLE_DIR_ITEMS if only is None or only in s]
    if only is not None and not items and not whole:
        raise SystemExit(f'--only {only!r} matched no items')
    for src, dst in items:
        s = os.path.join(BATCHES, src)
        if os.path.isdir(s):
            copy_tree(s, dst, manifest, dry)
        elif os.path.isfile(s):
            d = os.path.join(OUT, dst)
            if not dry:
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d)
            manifest[dst] = {'source': src, 'sha256': sha256(s), 'bytes': os.path.getsize(s)}
        else:
            print(f'(missing, skipped) {src}')
    for src, dst in whole:
        copy_tree(os.path.join(BATCHES, src), dst, manifest, dry)
    if dry:
        print(f'dry run: {len(manifest)} files would be published')
        for k in sorted(manifest):
            print(f'  {k}')
        return
    manifest_path = os.path.join(OUT, 'manifest.json')
    n_new = len(manifest)
    if only is not None and os.path.exists(manifest_path):
        # merge: a filtered run must not drop the entries it did not look at
        with open(manifest_path) as f:
            merged = json.load(f)
        merged.update(manifest)
        manifest = merged
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
    print(f'published {n_new} files to {os.path.relpath(OUT, ROOT)} '
          f'(manifest now lists {len(manifest)})')


if __name__ == '__main__':
    main()