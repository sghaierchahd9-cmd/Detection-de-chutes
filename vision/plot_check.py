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
import numpy as np

from features import CFG, FEATURE_NAMES, load_clean, frame_features,speed,smooth_causal, temporal_features
from prepare import resample_indices, frame_labels

DATA = Path(CFG["data_dir"])
md = pd.read_csv(DATA / "metadata.csv")
falls = md[(md.label == "fall") & md.kp_file.notna() & (md.fall_end > 0)]
normals = md[(md.label == "normal") & md.kp_file.notna()]
if len(sys.argv) > 1:
    q = sys.argv[1]
    match = (md[md.id == q])  # égalité exacte
    '''if match.empty:                                   # pas d'égalité exacte : on cherche un morceau
        match = falls[falls.id.str.contains(q, regex=False)]
    if match.empty:
        print(f"Aucune chute annotée ne correspond à '{q}'. Exemples d'ids :")
        print(falls.id.head(10).to_string(index=False))
        sys.exit(1)'''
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

fps_t = CFG["target_fps"]
T = int(r.n_frames)
# --- 1. Cadence native (25 fps) : la référence validée ---
xy_n = load_clean(DATA / r.kp_file, r.width, r.height)
F_n = frame_features(xy_n, r.height)
V_n = temporal_features(F_n, r.fps, CFG["smooth_s"], CFG["speed_lag_s"])
t_n = np.arange(len(V_n)) / r.fps                    # temps en secondes

# --- 2. Cadence cible (15 fps) ---
idx = resample_indices(T, r.fps, fps_t)
lab = frame_labels(r, T, idx)
print("T =", T, "| images à 15 fps :", len(idx), "| idx[:8] =", idx[:8], "| images 'chute' :", lab.sum())

xy_c = load_clean(DATA / r.kp_file, r.width, r.height, idx=idx, work_fps=fps_t)
print("xy_c :", xy_c.shape)
F_c = frame_features(xy_c, r.height)
V_c = temporal_features(F_c, fps_t, CFG["smooth_s"], CFG["speed_lag_s"])
t_c = idx / r.fps                                    # vrais instants des images gardées

# --- 3. Bande de chute en secondes ---
t0, t1 = r.fall_start / r.fps, r.fall_end / r.fps

# --- 4. Comparaison des pics dans la bande ---
for name in V_n.columns:
    vn = V_n[name].to_numpy()
    vc = V_c[name].to_numpy()
    mn = (t_n >= t0) & (t_n <= t1)
    mc = (t_c >= t0) & (t_c <= t1)
    pn = vn[mn][np.nanargmax(np.abs(vn[mn]))]
    pc = vc[mc][np.nanargmax(np.abs(vc[mc]))]
    print(f"{name:14s} pic 25 fps = {pn:8.3f} | pic 15 fps = {pc:8.3f} | rapport = {pc / pn:.2f}")

# --- 5. Graphique : 25 fps (gris) et 15 fps (orange), en secondes ---
fig, axes = plt.subplots(3, 1, figsize=(9, 8), sharex=True)
for ax, name in zip(axes, V_n.columns):
    ax.plot(t_n, V_n[name].to_numpy(), color="gray", label="25 fps")
    ax.plot(t_c, V_c[name].to_numpy(), color="tab:orange", label="15 fps")
    ax.axvspan(t0, t1, alpha=0.2, color="red")
    ax.axhline(0, color="black", linewidth=0.5)
    ax.set_ylabel(name)
axes[0].legend()
axes[-1].set_xlabel("temps (s)")
plt.tight_layout()
plt.savefig("check15.png", dpi=120)
plt.close()
