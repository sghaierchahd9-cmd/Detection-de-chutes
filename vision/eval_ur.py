import glob, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)

S1, S2, S3 = 50, -0.5, 50          # seuils finaux Le2i, NON réajustés
W, STEP, WARM = 30, 5, 6

def alerte(w):                      # colonnes : 0 trunk_angle, 4 d_trunk_angle, 5 d_head_hip
    return (np.nanmax(w[:, 4]) > S1) and (np.nanmin(w[:, 5]) < S2) and (np.nanmean(w[-10:, 0]) > S3)

rows = []
for f in sorted(glob.glob("featuresUR15/*.npz")):
    d = np.load(f, allow_pickle=True)
    X, vid = d["X"], str(d["vid"])
    is_fall = int(d["y"][0]) == 1
    n = len(X)
    strict = any(alerte(X[s:s + W]) for s in range(WARM, n - W + 1, STEP))
    court = n - WARM < W
    large = strict or (court and n - WARM >= 10 and alerte(X[WARM:]))
    rows.append((vid, is_fall, court, strict, large))

falls = [r for r in rows if r[1]]; norm = [r for r in rows if not r[1]]
for nom, k in (("strict", 3), ("fenêtre raccourcie", 4)):
    print(f"{nom:20s} chutes {sum(r[k] for r in falls)}/{len(falls)} | "
          f"normales avec alerte {sum(r[k] for r in norm)}/{len(norm)}")
print("séquences courtes :", [(r[0][-18:], r[1]) for r in rows if r[2]])
