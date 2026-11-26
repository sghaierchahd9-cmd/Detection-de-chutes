import sys, itertools, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)

path = sys.argv[1] if len(sys.argv) > 1 else "windowsUR.npz"   # ex: python baseline.py windows_s01.npz
d = np.load(path)
X, y, scene, vid = d["X"], d["y"], d["scene"], d["vid"]

s1 = np.nanmax(X[:, :, 4], axis=1)       # pic d_trunk_angle
s2 = np.nanmin(X[:, :, 5], axis=1)       # min d_head_hip
s3 = np.nanmean(X[:, -10:, 0], axis=1)   # angle du tronc, 10 dernieres images


def rule(a, b, c):
    return (s1 > a) & (s2 < b) & (s3 > c)   # NaN -> False (pas d'alerte)


def prf(pred, true):
    tp = (pred & true).sum(); fp = (pred & ~true).sum(); fn = (~pred & true).sum()
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f, tp, fp, fn


# Grille elargie (avant : S1 20-100, S2 -0.5 a -2.0, S3 20-60)
G1 = [20, 30, 40, 50, 60, 80, 100, 120, 150, 200]
G2 = [-0.05, -0.1, -0.2, -0.3, -0.5, -0.8, -1.0, -1.5, -2.0]
G3 = [10, 20, 30, 40, 50, 60, 70]
grid = list(itertools.product(G1, G2, G3))
ranges = (G1, G2, G3)

keep = y >= 0                                  # on exclut les ambigues
fall_vids = set(np.unique(vid[y == 1]))


def best_thresholds(mask):
    return max(grid, key=lambda g: prf(rule(*g)[mask], y[mask] == 1)[2])


def at_edge(best):
    names = ("S1", "S2", "S3")
    return [n for n, v, rg in zip(names, best, ranges) if v in (rg[0], rg[-1])]


print(f"fichier : {path} | grille : {len(grid)} combinaisons\n")
print(f"{'scene':15s} {'seuils(S1,S2,S3)':20s} {'P':>4s}  {'R':>4s}  {'F1':>4s}  chutes  normales_avec_alerte")

T = np.zeros(3)
tot_det = tot_fall = tot_fa = tot_norm = 0
for sc in np.unique(scene):
    tr = keep & (scene != sc)
    te = keep & (scene == sc)
    best = best_thresholds(tr)
    pred = rule(*best)
    p, r, f, tp, fp, fn = prf(pred[te], y[te] == 1)
    T += [tp, fp, fn]

    # par chute : detectee si au moins une fenetre positive de la video alerte
    fvids = np.unique(vid[te & (y == 1)])
    det = sum(pred[(vid == v) & (y == 1)].any() for v in fvids)

    # par video normale : fausse alerte si au moins une fenetre alerte
    nvids = [v for v in np.unique(vid[te]) if v not in fall_vids]
    fa = sum(pred[(vid == v) & keep].any() for v in nvids)

    tot_det += det; tot_fall += len(fvids); tot_fa += fa; tot_norm += len(nvids)
    warn = at_edge(best)
    flag = f"  <-- bord de grille : {','.join(warn)}" if warn else ""
    print(f"{sc:15s} {str(best):20s} {p:.2f}  {r:.2f}  {f:.2f}  {det:>2d}/{len(fvids):<2d}   {fa}/{len(nvids)}{flag}")

tp, fp, fn = T
p = tp / (tp + fp); r = tp / (tp + fn)
print(f"\nGLOBAL (fenetres) : P {p:.2f} | R {r:.2f} | F1 {2*p*r/(p+r):.2f}")
print(f"GLOBAL (chutes)   : {tot_det}/{tot_fall} detectees ({tot_det/tot_fall:.0%})")
print(f"GLOBAL (normales) : {tot_fa}/{tot_norm} videos normales avec au moins une alerte")

# Seuils finaux (a mettre dans config.yaml) : choisis sur les 4 scenes.
# Ces scores sont optimistes (seuils vus sur les donnees), ne pas les presenter comme performance.
final = best_thresholds(keep)
pf, rf, ff, *_ = prf(rule(*final)[keep], y[keep] == 1)
warn = at_edge(final)
print(f"\nSEUILS FINAUX (toutes scenes) : S1={final[0]}, S2={final[1]}, S3={final[2]}")
print(f"  (optimiste, vu sur tout le jeu) P {pf:.2f} | R {rf:.2f} | F1 {ff:.2f}")
if warn:
    print(f"  ATTENTION : {','.join(warn)} au bord de la grille, elargir encore")