import numpy as np
from pathlib import Path
from features import FEATURE_NAMES

COLS = FEATURE_NAMES + ["d_trunk_angle", "d_head_hip", "d_hip_y"]
files = sorted(Path("features15").glob("*.npz"))

Xs, ys = [], []
for f in files:
    d = np.load(f)
    Xs.append(d["X"]); ys.append(d["y"])

X, y = np.vstack(Xs), np.concatenate(ys)
print("vidéos :", len(files), "| images :", len(X),
      "| images 'chute' :", int(y.sum()), f"({y.mean():.1%})")

print("NaN par colonne :")
for c, p in zip(COLS, np.isnan(X).mean(axis=0)):
    print(f"  {c:14s} {p:.1%}")

fall_len = np.array([int(v.sum()) for v in ys if v.sum() > 0])
print("vidéos avec chute :", len(fall_len),
      "| sans aucune image positive :", len(ys) - len(fall_len))
print("durée de chute (images à 15 fps) min / médiane / max :",
      fall_len.min(), int(np.median(fall_len)), fall_len.max())
print("durées < 6 images (0,4 s) :", int((fall_len < 6).sum()))