import numpy as np
d = np.load("windowsUR.npz")
y, nf, scene = d["y"], d["nan_frac"], d["scene"]

for lab, name in [(1, "positives"), (0, "négatives"), (-1, "ambiguës")]:
    m = y == lab
    print(f"{name:10s} n={m.sum():4d} | nan_frac moyen {nf[m].mean():.3f} | > 0.3 : {(nf[m] > 0.3).sum()} ({(nf[m] > 0.3).mean():.0%})")

print("\npar scène (positives > 0.3 / positives) :")
for s in np.unique(scene):
    m = (y == 1) & (scene == s)
    print(f"  {s:15s} {(nf[m] > 0.3).sum():3d} / {m.sum():3d}")
import warnings
warnings.filterwarnings("ignore", category=RuntimeWarning)  # fenêtres 100 % NaN

X, y, scene = d["X"], d["y"], d["scene"]

s_peak  = np.nanmax(X[:, :, 4], axis=1)           # d_trunk_angle
s_head  = np.nanmin(X[:, :, 5], axis=1)           # d_head_hip
s_lying = np.nanmean(X[:, -10:, 0], axis=1)       # trunk_angle fin de fenêtre

keep = y >= 0
for name, s in [("pic d_trunk_angle", s_peak), ("min d_head_hip", s_head), ("angle fin", s_lying)]:
    for lab in (1, 0):
        v = s[keep & (y == lab)]
        v = v[~np.isnan(v)]
        print(f"{name:18s} classe {lab} : p10 {np.percentile(v,10):7.1f} | médiane {np.median(v):7.1f} | p90 {np.percentile(v,90):7.1f}")