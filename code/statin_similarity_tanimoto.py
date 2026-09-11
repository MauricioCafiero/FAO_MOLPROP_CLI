#!/usr/bin/env python3
"""statin_similarity_tanimoto.py - ECFP/Tanimoto similarity of the docking arm's
agentic 5x4 self-critic molecules vs the six known statins.

Molecules: all unique (InChIKey-deduplicated) compounds from the four docking
self-critic 5x4 batches. Fingerprints: 2048-bit ECFP via scikit-fingerprints.
Similarity: Tanimoto, agentic molecule x statin.

Run in the sim_assist sim-env (needs skfp + rdkit + pandas + numpy):
  source ~/python_mac/sim_assist/sim-env/bin/activate
  python code/statin_similarity_tanimoto.py

Writes results/batches/analysis/statin_similarity_docking_selfcritic_5x4.csv
(one row per unique molecule: six per-statin Tanimoto columns, max, best
statin, proposer, best docking score) and prints the per-model summary table
plus the statin x statin reference matrix (intra/inter-family yardsticks).
"""
import os

import numpy as np
import pandas as pd
from skfp.fingerprints import ECFPFingerprint
from skfp.preprocessing import MolFromSmilesTransformer
from rdkit import Chem
from rdkit.Chem import inchi

_HERE = os.path.dirname(os.path.abspath(__file__))  # code/
_ROOT = os.path.dirname(_HERE)  # FAO_MOLPROP_CLI root
BATCHES_DIR = os.path.join(_ROOT, 'results', 'batches')
OUT_CSV = os.path.join(BATCHES_DIR, 'analysis', 'statin_similarity_docking_selfcritic_5x4.csv')

# the docking arm's self-critic 5x4 batches (adversary = same model).
# No deepseek self-critic batch exists in the docking arm.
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
    """name -> SMILES from lipinski_known_results.txt (name line ends ':',
    SMILES is the text before the first ':' on the following QED= line)."""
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
    frames = []
    for d, proposer in BATCHES:
        c = pd.read_csv(os.path.join(BATCHES_DIR, d, 'analysis', f'compounds_{d}.csv'))
        c['proposer'] = proposer
        frames.append(c)
    allm = pd.concat(frames)

    statins = load_statins()
    labels = list(statins)

    molmap = {}
    for s in allm.canonical_smiles.dropna().unique():
        m = Chem.MolFromSmiles(s)
        if m is None:
            continue
        molmap.setdefault(inchi.MolToInchiKey(m), s)
    agent_smis = list(molmap.values())
    print(f'{len(allm)} rows -> {len(agent_smis)} unique molecules')

    mols = MolFromSmilesTransformer().transform(agent_smis + list(statins.values()))
    X = np.asarray(ECFPFingerprint(n_jobs=1, sparse=False).transform(mols))
    A = X[:len(agent_smis)].astype(np.int64)
    S = X[len(agent_smis):].astype(np.int64)
    inter = A.dot(S.T)
    union = A.sum(1)[:, None] + S.sum(1)[None, :] - inter
    T = inter / union

    sim = pd.DataFrame(T, columns=labels)
    sim.insert(0, 'canonical_smiles', agent_smis)
    sim.insert(1, 'inchikey', list(molmap.keys()))
    sim.insert(2, 'proposer', [allm[allm.canonical_smiles == s].proposer.iloc[0] for s in agent_smis])
    sim.insert(3, 'docking', [allm[allm.canonical_smiles == s].docking.min() for s in agent_smis])
    sim['max_tanimoto'] = T.max(1)
    sim['best_statin'] = [labels[i] for i in T.argmax(1)]
    sim.sort_values('max_tanimoto', ascending=False, inplace=True)
    sim.to_csv(OUT_CSV, index=False)
    print('wrote', OUT_CSV)

    ti = [labels.index(x) for x in TYPE1]
    tw = [labels.index(x) for x in TYPE2]
    rows = []
    for p, g in sim.groupby('proposer'):
        idx = [agent_smis.index(s) for s in g.canonical_smiles]
        M = T[idx]
        rows.append(dict(proposer=p, n=len(g), T1_mean=M[:, ti].mean(), T1_max=M[:, ti].max(),
                         T2_mean=M[:, tw].mean(), T2_max=M[:, tw].max(),
                         all_mean=M.mean(), all_max=M.max()))
    print()
    print(pd.DataFrame(rows).sort_values('all_max', ascending=False).to_string(
        index=False, float_format=lambda x: f'{x:.3f}'))

    Xs = np.asarray(ECFPFingerprint(n_jobs=1, sparse=False).transform(
        MolFromSmilesTransformer().transform(list(statins.values())))).astype(np.int64)
    i2 = Xs.dot(Xs.T)
    u2 = Xs.sum(1)[:, None] + Xs.sum(1)[None, :] - i2
    S = i2 / u2
    print()
    print('statin x statin ECFP Tanimoto:')
    for i, la in enumerate(labels):
        print(f'{la[:13]:<13}' + '  '.join(f'{S[i, j]:7.3f}' for j in range(len(labels))))
    intra1 = [S[i, j] for i in ti for j in ti if i < j]
    intra2 = [S[i, j] for i in tw for j in tw if i < j]
    inter = [S[i, j] for i in ti for j in tw]
    print(f'intra type-1 mean {np.mean(intra1):.3f} | intra type-2 mean {np.mean(intra2):.3f} '
          f'| inter-family mean {np.mean(inter):.3f} (min {np.min(inter):.3f}, max {np.max(inter):.3f})')


if __name__ == '__main__':
    main()