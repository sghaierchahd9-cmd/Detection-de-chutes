import argparse, glob, numpy as np, yaml
from features import ALL_FEATURES, N_FEATURES

ap = argparse.ArgumentParser()
ap.add_argument("--features-dir", default="features15")        # dossier des .npz de build_features.py
ap.add_argument("--out", default="windows.npz")                # ex : windows_s01.npz, windowsUR.npz
args = ap.parse_args()

cfg = yaml.safe_load(open("config.yaml"))
W, STEP, POS = cfg["window"], cfg["window_step"], cfg["pos_frac"]
WARMUP = round(cfg["speed_lag_s"] * cfg["target_fps"])         # même arrondi que features.speed
print(f"smooth_s = {cfg['smooth_s']} | dossier = {args.features_dir} | sortie = {args.out}")

Xs, ys, vids, scenes, starts, nans = [], [], [], [], [], []
no_pos = []

for f in sorted(glob.glob(f"{args.features_dir}/*.npz")):
    d = np.load(f, allow_pickle=True)
    X, y = d["X"], d["y"]
    assert X.shape[1] == N_FEATURES, f"{f} : {X.shape[1]} colonnes au lieu de {N_FEATURES}"
    if "names" in d.files:                                      # présent si build_features.py sauve ALL_FEATURES
        assert list(d["names"]) == ALL_FEATURES, f"{f} : ordre des colonnes différent de ALL_FEATURES"
    vid, scene = str(d["vid"]), str(d["scene"])
    fall_len = int((y == 1).sum())
    n_pos = 0
    for s in range(WARMUP, len(X) - W + 1, STEP):
        ov = int((y[s:s+W] == 1).sum())
        if fall_len == 0 or ov == 0:
            lab = 0
        elif ov / fall_len >= POS:
            lab = 1; n_pos += 1
        else:
            lab = -1
        Xw = X[s:s+W]
        Xs.append(Xw); ys.append(lab); vids.append(vid)
        scenes.append(scene); starts.append(s)
        nans.append(np.isnan(Xw).mean())
    if fall_len > 0 and n_pos == 0:
        no_pos.append(vid)

np.savez(args.out, X=np.array(Xs, dtype=np.float32), y=np.array(ys),
         vid=np.array(vids), scene=np.array(scenes),
         start=np.array(starts), nan_frac=np.array(nans),
         feature_names=np.array(ALL_FEATURES), smooth_s=cfg["smooth_s"])

y = np.array(ys)
print("fenêtres :", len(y), "| pos", (y==1).sum(), "| neg", (y==0).sum(), "| ambiguës", (y==-1).sum())
print("nan_frac moyen :", np.mean(nans).round(3), "| > 0.3 :", (np.array(nans) > 0.3).sum())
print("chutes SANS fenêtre positive :", no_pos)