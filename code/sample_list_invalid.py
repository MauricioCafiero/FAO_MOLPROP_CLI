#!/usr/bin/env python3
"""Sample invalid tokens from design-list lines to characterise them."""
import collections
import random
import glob
from smiles_list_validity import model_blocks, listed_tokens, run  # noqa
from rdkit import Chem

random.seed(1)
bad = collections.Counter()
good = 0
examples = collections.defaultdict(list)
pool = sorted(glob.glob('few_shot/*/rep*/*.md')) + sorted(glob.glob('zero_shot/*/rep*/*.md'))
for md in random.sample(pool, min(40, len(pool))):
    text = open(md).read()
    seen = set()
    for blk in model_blocks(text):
        for t in listed_tokens(blk):
            mol = Chem.MolFromSmiles(t)
            if mol:
                good += 1
            elif t not in seen:
                seen.add(t)
                bad[t] += 1
print('valid listed tokens:', good)
print('invalid listed tokens (sample of 40 runs):')
for t, n in bad.most_common(35):
    print(f'  {n:2}x {t}')