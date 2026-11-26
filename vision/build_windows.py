import glob, numpy as np, yaml

cfg = yaml.safe_load(open("config.yaml"))
W, STEP, POS = cfg["window"], cfg["window_step"], cfg["pos_frac"]
WARMUP = int(cfg["speed_lag_s"]*cfg["target_fps"])

Xs, ys, vids, scenes, starts, nans = [], [], [], [], [], []
no_pos = []

for f in sorted(glob.glob("featuresUR15/*.npz")):
    d = np.load(f, allow_pickle=True)
    X, y = d["X"], d["y"]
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

np.savez("windowsUR.npz", X=np.array(Xs, dtype=np.float32), y=np.array(ys),
         vid=np.array(vids), scene=np.array(scenes),
         start=np.array(starts), nan_frac=np.array(nans))

y = np.array(ys)
print("fenêtres :", len(y), "| pos", (y==1).sum(), "| neg", (y==0).sum(), "| ambiguës", (y==-1).sum())
print("nan_frac moyen :", np.mean(nans).round(3), "| > 0.3 :", (np.array(nans) > 0.3).sum())
print("chutes SANS fenêtre positive :", no_pos)