import re
import numpy as np
import pandas as pd
from pathlib import Path

from features import CFG, load_clean, frame_features, temporal_features
from prepare import resample_indices, frame_labels

# --- À ADAPTER : copie ces deux lignes depuis ton plot_check.py ---
DATA = Path("fall_keypoints")        # dossier des .npy
MD_PATH = Path("fall_keypoints/metadata.csv")                 # chemin de metadata.csv
# -----------------------------------------------------------------

OUT = Path("featuresUR15")
OUT.mkdir(exist_ok=True)

FPS = CFG["target_fps"]
SMOOTH_S = CFG.get("smooth_s", 0.2)
LAG_S = CFG.get("speed_lag_s", 0.4)

md = pd.read_csv(MD_PATH)
md = md[(md.dataset.str.lower() == "urfall") & md.kp_file.notna()]
print(f"{len(md)} vidéos UR à traiter | fps cible = {FPS} | smooth_s = {SMOOTH_S} | lag_s = {LAG_S}")

n_ok, echecs = 0, []
for r in md.itertuples():
    try:
        T = int(r.n_frames)
        idx = resample_indices(T, r.fps, FPS)
        lab = frame_labels(r, T, idx)
        xy = load_clean(DATA / r.kp_file, r.width, r.height, idx=idx, work_fps=FPS)
        F = frame_features(xy, r.height)
        V = temporal_features(F, FPS, SMOOTH_S, LAG_S)
        X = np.hstack([F.to_numpy(), V.to_numpy()]).astype(np.float32)   # (T15, 7)
        assert len(X) == len(lab), f"X={len(X)} lignes, lab={len(lab)}"
        name = re.sub(r"[^\w\-]", "_", r.id)
        np.savez_compressed(OUT / f"{name}.npz", X=X, y=lab, scene=r.group, vid=r.id)
        n_ok += 1
    except Exception as ex:
        echecs.append((r.id, repr(ex)))

print(f"\nOK : {n_ok} | échecs : {len(echecs)}")
for i, msg in echecs:
    print("  ECHEC", i, "->", msg)