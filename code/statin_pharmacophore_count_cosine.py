#!/usr/bin/env python3
"""statin_pharmacophore_count_cosine.py - ODDT feature-count cosine similarity
of the docking arm's agentic 5x4 self-critic molecules vs the six statins.

REJECTED METRIC - kept only to reproduce the footnote in
STATIN_SIMILARITY_SELFCRITIC_5X4.md. Each molecule is embedded as one 3D
conformer (ETKDGv3 x5, MMFF, lowest kept, via sim_assist's
embed_best_conformer), atoms are typed by ODDT atom_dict into 7 pharmacophore
categories, and similarity is the cosine of the two count vectors. The metric
never compares feature positions, so it compresses all similarities upward
(statin inter-family 0.748) and rewards tiny fragments - see the doc footnote
for why it was rejected.

Run in the sim_assist sim-env (needs oddt + skfp + rdkit):
  source ~/python_mac/sim_assist/sim-env/bin/activate
  python code/statin_pharmacophore_count_cosine.py

Writes results/batches/analysis/statin_pharmacophore3d_selfcritic_5x4.csv.
"""
import os
import sys

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))  # code/
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.expanduser('~/python_mac/sim_assist/code'))
from similarity_functions import _pharm_counts_for_smiles, _pharm_cosine_similarity  # noqa: E402

BATCHES_DIR = os.path.join(_ROOT, 'results', 'batches')
OUT_CSV = os.path.join(BATCHES_DIR, 'analysis', 'statin_pharmacophore3d_selfcritic_5x4.csv')

BATCHES = [
    ('openai_gpt-5.2_vs_openai_5x4', 'gpt-5.2'),
    ('anthropic-haiku-4-5_vs_anthropic_5x4', 'haiku-4.5'),
    ('gemini-3-flash-preview_vs_gemini_5x4', 'Gemini 3-flash'),
    ('ollama_kimi-k2.6_vs_ollama_5x4', 'kimi k2.6'),
]
STATINS_FILE = os.path.expanduser(
    '~/Library/CloudStorage/OneDrive-UniversityofReading/Research-Reading/'
    'Python/python_bootcamp/FragGrow/MolecularPropertyOptimization/results/'
    'lipinski_known_results.txt')
TYPE1 = ['Simvastatin', 'Lovastatin', 'Pravastatin']
TYPE2 = ['Atorvastatin', 'Rosuvastatin', 'Fluvastatin']


def load_statins(path=STATINS_FILE):
    statins, name = {}, None
    for line in open(path):
        st = line.strip()
        if st.endswith(':') and 'QED' not in st and 'Average' not in st and not st.startswith('-'):
            name = st[:-1]
        elif 'QED=' in st and name:
            statins[name] = st.split(':')[0]
            name = None
    return statins


def main():
    sim = pd.read_csv(os.path.join(BATCHES_DIR, 'analysis',
                                   'statin_similarity_docking_selfcritic_5x4.csv'))
    agent = sim.canonical_smiles.tolist()
    statins = load_statins()
    labels = list(statins)

    counts = {}
    for s in dict.fromkeys(agent + list(statins.values())):
        counts[s] = _pharm_counts_for_smiles(s)
    print(f'embedded {len(counts)}/{len(agent) + len(labels)} unique molecules')

    T = np.array([[_pharm_cosine_similarity(counts[s], counts[statins[l]]) for l in labels]
                  for s in agent])
    ti = [labels.index(x) for x in TYPE1]
    tw = [labels.index(x) for x in TYPE2]

    out = pd.DataFrame(T, columns=labels)
    out.insert(0, 'canonical_smiles', agent)
    out.insert(1, 'proposer', sim.proposer.values)
    out['max_p3d'] = T.max(1)
    out['best_statin'] = [labels[i] for i in T.argmax(1)]
    out.sort_values('max_p3d', ascending=False, inplace=True)
    out.to_csv(OUT_CSV, index=False)
    print('wrote', OUT_CSV)

    rows = []
    for p, g in out.groupby('proposer'):
        idx = [agent.index(s) for s in g.canonical_smiles]
        M = T[idx]
        rows.append(dict(proposer=p, n=len(g), T1_mean=M[:, ti].mean(), T1_max=M[:, ti].max(),
                         T2_mean=M[:, tw].mean(), T2_max=M[:, tw].max(),
                         all_mean=M.mean(), all_max=M.max()))
    print()
    print(pd.DataFrame(rows).sort_values('all_max', ascending=False).to_string(
        index=False, float_format=lambda x: f'{x:.3f}'))


if __name__ == '__main__':
    main()