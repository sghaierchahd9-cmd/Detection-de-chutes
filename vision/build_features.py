import argparse
import re
import numpy as np
import pandas as pd
from pathlib import Path

from features import CFG, ALL_FEATURES, load_clean, compute_features
from prepare import resample_indices, frame_labels

# --- À ADAPTER : copie ces deux lignes depuis ton plot_check.py ---
DATA = Path("fall_keypoints")                    # dossier des .npy
MD_PATH = Path("fall_keypoints/metadata.csv")    # chemin de metadata.csv
# -----------------------------------------------------------------

ap = argparse.ArgumentParser()
ap.add_argument("--dataset", required=True, help="valeur de la colonne dataset (ex : urfall)")
ap.add_argument("--out", required=True, help="dossier de sortie (ex : featuresUR15, features15)")
args = ap.parse_args()

OUT = Path(args.out)
OUT.mkdir(exist_ok=True)

FPS = CFG["target_fps"]
# Pas de valeur par défaut : si smooth_s ou speed_lag_s manquent dans config.yaml, on veut une erreur.
print(f"dataset = {args.dataset} | sortie = {OUT} | fps cible = {FPS} | "
      f"smooth_s = {CFG['smooth_s']} | lag_s = {CFG['speed_lag_s']} | k_gap_s = {CFG['k_gap_s']}")

md = pd.read_csv(MD_PATH)
sel = md[(md.dataset.str.lower() == args.dataset.lower()) & md.kp_file.notna()]
if sel.empty:
    raise SystemExit(f"Aucune vidéo pour dataset='{args.dataset}'. Valeurs présentes : {sorted(md.dataset.dropna().unique())}")
md = sel
print(f"{len(md)} vidéos à traiter")

n_ok, echecs = 0, []
for r in md.itertuples():
    try:
        T = int(r.n_frames)
        idx = resample_indices(T, r.fps, FPS)
        lab = frame_labels(r, T, idx)
        xy = load_clean(DATA / r.kp_file, r.width, r.height, idx=idx, work_fps=FPS)
        X = compute_features(xy, r.height, FPS).to_numpy().astype(np.float32)   # (T15, 7), ordre ALL_FEATURES
        assert len(X) == len(lab), f"X={len(X)} lignes, lab={len(lab)}"
        name = re.sub(r"[^\w\-]", "_", r.id)
        np.savez_compressed(OUT / f"{name}.npz", X=X, y=lab, scene=r.group, vid=r.id,
                            names=np.array(ALL_FEATURES), smooth_s=CFG["smooth_s"])
        n_ok += 1
    except Exception as ex:
        echecs.append((r.id, repr(ex)))

print(f"\nOK : {n_ok} | échecs : {len(echecs)}")
for i, msg in echecs:
    print("  ECHEC", i, "->", msg)