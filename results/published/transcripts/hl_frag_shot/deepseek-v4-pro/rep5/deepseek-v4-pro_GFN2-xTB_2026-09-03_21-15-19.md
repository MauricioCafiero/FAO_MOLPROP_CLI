# Frag-Shot Design Session - 2026-09-03_21-15-19
# method: GFN2-xTB | main model: deepseek-v4-pro (think=n/a) | adversary: none

# Initial model response:
I’ll prioritize **push–pull donor–acceptor architectures**, **extended π-conjugation**, and **quinoidal/thiophene-based motifs**, because these are well-known to shrink the HOMO–LUMO gap.  
The values below are rough estimates for **GFN2-xTB**; actual calculations should be run to confirm.

| # | SMILES | Rationale | Est. GFN2-xTB gap (eV) |
|---|---|---|---|
| 1 | `CN(C)c1ccc(/C=C/c2ccc(/C=C/[N+](=O)[O-])cc2)cc1` | Stilbene-based D–π–A with strong dimethylamino donor and nitrovinyl acceptor. Moderate conjugation. | 1.3–1.5 |
| 2 | `CN(C)c1ccc(/C=C/C=C/c2ccc(/C=C/[N+](=O)[O-])cc2)cc1` | Extended butadiene bridge increases conjugation and reduces the gap relative to stilbene. | 1.1–1.3 |
| 3 | `CN(C)c1ccc(-c2ccc(/C=C/c3ccc(/C=C/[N+](=O)[O-])cc3)s2)cc1` | Thiophene inserted into the π-bridge; sulfur-rich heterocycles often lower the gap. | 1.0–1.2 |
| 4 | `[O-]c1ccc(/C=C/c2ccc(/C=C/[N+](=O)[O-])cc2)cc1` | Anionic phenoxide is a very strong donor; combined with nitrovinyl acceptor gives strong charge-transfer character. | 0.7–1.0 |
| 5 | `CN(C)c1ccc(-c2sc(=C(C#N)C#N)cc2)cc1` | Quinoidal thiophene with dicyanomethylene acceptor and dimethylamino donor; strong quinoidal character leads to a very small gap. | 0.6–0.9 |

**General reasoning:**  
- Strong donor groups (dimethylamino, phenoxide) raise the HOMO.  
- Strong acceptor groups (nitrovinyl, dicyanomethylene) lower the LUMO.  
- Extended π-conjugation and quinoidal structures further narrow the gap.  
- GFN2-xTB tends to underestimate gaps compared to higher-level DFT, so these estimates are intentionally conservative.

# Session end: Done
