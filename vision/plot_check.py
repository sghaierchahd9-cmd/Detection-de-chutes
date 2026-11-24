"""
plot_check.py : contrôle visuel des indicateurs sur UNE vidéo de chute.

Usage :  python plot_check.py            (première chute annotée)
         python plot_check.py <id_video> (id tel qu'écrit dans metadata.csv)

Attendu : trunk_angle monte vers 70-90 deg pendant la chute ; head_hip s'effondre ;
bbox_ratio passe de < 1 à > 1. Sinon : bug dans les formules, à corriger avant J3.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from features import CFG, FEATURE_NAMES, load_clean, frame_features

DATA = Path(CFG["data_dir"])
md = pd.read_csv(DATA / "metadata.csv")
falls = md[(md.label == "fall") & md.kp_file.notna() & (md.fall_end > 0)]

if len(sys.argv) > 1:
    q = sys.argv[1]
    match = falls[falls.id == q]
    if match.empty:                                   # pas d'égalité exacte : on cherche un morceau
        match = falls[falls.id.str.contains(q, regex=False)]
    if match.empty:
        print(f"Aucune chute annotée ne correspond à '{q}'. Exemples d'ids :")
        print(falls.id.head(10).to_string(index=False))
        sys.exit(1)
    r = match.iloc[0]
else:
    r = falls.iloc[0]
xy = load_clean(DATA / r.kp_file, r.width, r.height)
F = frame_features(xy, r.height)
s, e = int(r.fall_start), int(r.fall_end)

fig, axes = plt.subplots(len(FEATURE_NAMES), 1, figsize=(9, 8), sharex=True)
for ax, name in zip(axes, FEATURE_NAMES):
    ax.plot(F[name].values)
    ax.axvspan(s, e, alpha=0.2, color="red")
    ax.set_ylabel(name)
axes[-1].set_xlabel("image")
fig.suptitle(f"{r.id} (chute : images {s} à {e})")
fig.tight_layout()
out = f"check_{r.id}.png"
fig.savefig(out, dpi=120)
print("sauvegardé :", out)