"""
 fixe k (images de recopie max) .

Garder la dernière pose pendant k images commet une erreur égale à
|angle(t) - angle(t - k)|. On la mesure pendant les chutes Le2i annotées,
sur les images valides (sans remplissage), pour k = 1..12.

Règle fixée AVANT les chiffres :
  k retenu = plus grand k (en partant de 1) dont la MÉDIANE de l'erreur reste <= SEUIL_DEG.
  Le p90 est affiché à titre indicatif, il ne décide pas.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from features import CFG, load_keypoints, mask_visibility, trunk_angle

SEUIL_DEG = 10
K_MAX = 12

md = pd.read_csv(Path(CFG["data_dir"]) / "metadata.csv")
falls = md[(md.label == "fall") & md.kp_file.notna() & (md.fall_end > 0)]

errs = {k: [] for k in range(1, K_MAX + 1)}
fps_list = []
for _, r in falls.iterrows():
    xy, vis = load_keypoints(Path(CFG["data_dir"]) / r.kp_file, r.width, r.height)
    xy = mask_visibility(xy, vis)          # PAS de remplissage : on mesure sur du vrai
    a = trunk_angle(xy)
    T=len(a)
    s, e = int(r.fall_start), min(int(r.fall_end), T - 1)
    fps_list.append(r.fps)
    for k in errs:
        if e + 1 - s <= k:
            continue
        d = np.abs(a[s + k : e + 1] - a[s : e + 1 - k])
        errs[k].extend(d[~np.isnan(d)])

fps = float(np.nanmedian(fps_list)) if fps_list else CFG["fps_default"]
print(f"{len(falls)} chutes Le2i annotées, fps médian = {fps:.1f}\n")
print(f"{'k':>3} {'durée':>7} {'médiane':>9} {'p90':>8} {'n':>7}")

k_star = 0
stop = False
for k, d in errs.items():
    d = np.array(d)
    med, p90 = np.median(d), np.percentile(d, 90)
    print(f"{k:>3} {k / fps:>6.2f}s {med:>8.1f}° {p90:>7.1f}° {len(d):>7}")
    if not stop and med <= SEUIL_DEG:
        k_star = k
    else:
        stop = True

print(f"\n=> k retenu (médiane <= {SEUIL_DEG}°) : {k_star}  ({k_star / fps:.2f} s)")
print("Mets cette valeur dans config.yaml (k_gap), puis ne la change plus.")