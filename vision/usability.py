"""

Mesure, sur les chutes Le2i, la part d'images à tronc utilisable avant / pendant / après
la chute, SANS remplissage (k=0) puis AVEC remplissage causal (k = config.yaml).
Règle fixée avant les chiffres : segment problématique si < usability_min (80 %).
Aucune vidéo n'est retirée de l'évaluation.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from features import CFG, load_clean, torso_points, usable_mask, longest_gap

DATA = Path(CFG["data_dir"])
THR = CFG["usability_min"]
K = CFG["k_gap"]


def seg_mean(ok, a, b):
    seg = ok[a:b]
    return seg.mean() if len(seg) else np.nan


md = pd.read_csv(DATA / "metadata.csv")
md = md[md.kp_file.notna()]

rows = []
for _, r in md.iterrows():
    path = DATA / r.kp_file
    d = dict(id=r.id, scene=r.scene, label=r.label)
    for tag, k in (("k0", 0), (f"k{K}", K)):
        xy = load_clean(path, r.width, r.height, k=k)
        _, _, L = torso_points(xy)
        ok = usable_mask(L)
        d[f"tout_{tag}"] = ok.mean()
        if r.label == "fall" and r.fall_end > 0:
            s, e = int(r.fall_start), int(r.fall_end)
            d[f"avant_{tag}"] = seg_mean(ok, 0, s)
            d[f"pendant_{tag}"] = seg_mean(ok, s, e + 1)
            d[f"apres_{tag}"] = seg_mean(ok, e + 1, len(ok))
            d[f"gap_pendant_{tag}"] = longest_gap(~ok[s : e + 1])
    rows.append(d)

df = pd.DataFrame(rows)
df.to_csv("torso_usability.csv", index=False)

falls = df[df.label == "fall"].dropna(subset=["avant_k0"])
print(f"{len(falls)} chutes Le2i annotées\n")
print(f"{'segment':<10} {'sans remplissage':>18} {f'avec k={K}':>14}")
for seg in ("avant", "pendant", "apres"):
    n0 = (falls[f"{seg}_k0"] < THR).sum()
    n1 = (falls[f"{seg}_k{K}"] < THR).sum()
    print(f"{seg:<10} {n0:>12} / {len(falls)}  {n1:>8} / {len(falls)}")

print(f"\nChutes dont 'pendant' reste < {THR} avec k={K} :")
cols = ["id", "scene", "pendant_k0", f"pendant_k{K}", f"gap_pendant_k{K}"]
print(falls[falls[f"pendant_k{K}"] < THR].sort_values(f"pendant_k{K}")[cols].to_string(index=False))