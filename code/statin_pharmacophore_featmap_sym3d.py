#!/usr/bin/env python3
"""statin_pharmacophore_featmap_sym3d.py - symmetric multi-conformer RDKit
FeatMap 3D pharmacophore similarity of the docking arm's agentic 5x4
self-critic molecules vs the six statins.  This is the metric documented as
the 3D section of analysis/STATIN_SIMILARITY_SELFCRITIC_5X4.md.

Method: each molecule is embedded as 5 ETKDGv3/MMFF-optimized conformers
(seed 0xf00d); pharmacophore features come from RDKit's BaseFeatures.fdef
(Donor/Acceptor/NegIonizable/PosIonizable/ZnBinder/Aromatic/LumpedHydrophobe)
with the FeatMap parameters reused from MoDrAg_CLI's pharmfeature_node.  For
every reference-query conformer pair the query is O3A-aligned onto the
reference and scored in BOTH coverage directions (fraction of query features
captured by the reference's FeatMap + fraction of reference features captured
by the query's FeatMap); the pair score is the mean of the two directions,
maximized over the 5x5 conformer pairs.

Corrections vs the unmodified pharmfeature_node score (single conformer,
min(n_query, n_ref) normalization): the min-normalization rewards tiny
fragments (a 2-feature fragment scores 1.0) and the single conformer adds
alignment noise (statin x statin diagonal 0.43-0.83, families inseparable).
With the corrections the diagonal is 1.00 and families separate cleanly.

Run in the MoDrAg_CLI modrag-env (needs rdkit + pandas + numpy):
  source <MoDrAg_CLI>/code/modrag-env/bin/activate
  python code/statin_pharmacophore_featmap_sym3d.py

Writes results/batches/analysis/
statin_pharmacophore_featmap_sym3d_selfcritic_5x4.csv and prints the per-model
summary table plus the statin x statin reference matrix.
"""
import os
import sys

import numpy as np
import pandas as pd
from rdkit import Chem
from rdkit.Chem import AllChem, rdMolAlign
from rdkit.Chem.FeatMaps import FeatMaps

_HERE = os.path.dirname(os.path.abspath(__file__))  # code/
_ROOT = os.path.dirname(_HERE)
BATCHES_DIR = os.path.join(_ROOT, 'results', 'batches')
OUT_CSV = os.path.join(BATCHES_DIR, 'analysis',
                       'statin_pharmacophore_featmap_sym3d_selfcritic_5x4.csv')

# feature factory + FeatMap params come from MoDrAg_CLI's pharmfeature tool
sys.path.insert(0, os.path.expanduser(
    '~/Library/CloudStorage/OneDrive-UniversityofReading/Research-Reading/'
    'Python/python_bootcamp/MoDrAg_CLI/code'))
from modrag_property_functions import fdef, fmParams  # noqa: E402

N_CONFS = 5
KEEP = ('Donor', 'Acceptor', 'NegIonizable', 'PosIonizable', 'ZnBinder',
        'Aromatic', 'LumpedHydrophobe')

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


def embed_confs(smiles, k=N_CONFS):
    m = Chem.MolFromSmiles(smiles)
    if m is None:
        return None, []
    m = Chem.AddHs(m)
    p = AllChem.ETKDGv3()
    p.randomSeed = 0xf00d
    cids = list(AllChem.EmbedMultipleConfs(m, k, p))
    if not cids:
        p.useRandomCoords = True
        cids = list(AllChem.EmbedMultipleConfs(m, k, p))
        if not cids:
            return None, []
    AllChem.MMFFOptimizeMoleculeConfs(m, numThreads=1)
    return m, cids


def feats(m, cid):
    return [f for f in fdef.GetFeaturesForMol(m, confId=cid) if f.GetFamily() in KEEP]


def pair_score(ref, refcids, refF, qry, qrycids, qryF):
    """Symmetric FeatMap coverage (mean of the two directions), best over
    conformer pairs after O3A alignment.  0.0 if either side has no features."""
    best = 0.0
    for cr in refcids:
        fm_ref = FeatMaps.FeatMap(feats=refF[cr], weights=[1.0] * len(refF[cr]), params=fmParams)
        for cq in qrycids:
            saved = qry.GetConformer(cq).GetPositions().copy()
            rdMolAlign.GetO3A(prbMol=qry, refMol=ref, prbCid=cq, refCid=cr).Align()
            fq = qryF[cq]
            s = 0.0
            if len(fq) and len(refF[cr]):
                cov_q = fm_ref.ScoreFeats(fq) / len(fq)
                fm_q = FeatMaps.FeatMap(feats=fq, weights=[1.0] * len(fq), params=fmParams)
                cov_r = fm_q.ScoreFeats(refF[cr]) / len(refF[cr])
                s = 0.5 * (cov_q + cov_r)
            qry.GetConformer(cq).SetPositions(saved)
            best = max(best, s)
    return best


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

    mols, cids, F = {}, {}, {}
    for s in dict.fromkeys(agent + list(statins.values())):
        m, cc = embed_confs(s)
        mols[s], cids[s] = m, cc
        F[s] = {c: feats(m, c) for c in cc} if m is not None else {}
    ok = [s for s in mols if mols[s] is not None]
    print(f'embedded {len(ok)}/{len(agent) + len(labels)} unique molecules x{N_CONFS} confs')

    def score(a, b):
        return pair_score(mols[a], cids[a], F[a], mols[b], cids[b], F[b])

    T = np.array([[score(s, statins[l]) for l in labels] for s in agent])
    ti = [labels.index(x) for x in TYPE1]
    tw = [labels.index(x) for x in TYPE2]

    out = pd.DataFrame(T, columns=labels)
    out.insert(0, 'canonical_smiles', agent)
    out.insert(1, 'proposer', sim.proposer.values)
    out['max_sym3d'] = T.max(1)
    out['best_statin'] = [labels[i] for i in T.argmax(1)]
    out.sort_values('max_sym3d', ascending=False, inplace=True)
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

    S = np.array([[score(la, lb) for lb in labels] for la in labels])
    print()
    print('symmetric statin x statin matrix (rows = reference):')
    for i, la in enumerate(labels):
        print(f'{la[:13]:<13}' + '  '.join(f'{S[i, j]:7.3f}' for j in range(len(labels))))
    ti = [labels.index(x) for x in TYPE1]
    tw = [labels.index(x) for x in TYPE2]
    intra1 = [S[i, j] for i in ti for j in ti if i < j]
    intra2 = [S[i, j] for i in tw for j in tw if i < j]
    inter = [S[i, j] for i in ti for j in tw]
    print(f'diagonal mean {np.mean(np.diag(S)):.3f} | intra type-1 {np.mean(intra1):.3f} '
          f'| intra type-2 {np.mean(intra2):.3f} | inter-family {np.mean(inter):.3f} '
          f'(min {np.min(inter):.3f}, max {np.max(inter):.3f})')


if __name__ == '__main__':
    main()