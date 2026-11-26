"""Diagnostic UR Fall : DIAGNOSTIC SEULEMENT, aucun seuil n'est modifie.

Usage : python diag_ur.py            (depuis le dossier qui contient featuresUR15/)
"""
import glob
import warnings
import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

S1, S2, S3 = 50, -0.5, 50          # seuils finaux Le2i, NON reajustes
W, STEP, WARM, FPS = 30, 5, 6, 15


def scores(w):
    """Memes 3 scores que baseline.py : (pic vitesse tronc, min vitesse tete-hanche, angle fin)."""
    return (np.nanmax(w[:, 4]), np.nanmin(w[:, 5]), np.nanmean(w[-10:, 0]))


seqs = []   # (nom, is_fall, array (n_fenetres, 3), array des debuts)
for f in sorted(glob.glob("featuresUR15/*.npz")):
    d = np.load(f, allow_pickle=True)
    X, vid = d["X"], str(d["vid"])
    is_fall = int(d["y"][0]) == 1
    starts = list(range(WARM, len(X) - W + 1, STEP))
    if not starts:
        continue                                   # sequence courte : pas de fenetre complete
    sc = np.array([scores(X[s:s + W]) for s in starts])
    seqs.append((vid, is_fall, sc, np.array(starts)))


def cond(sc):
    """Matrice booleenne (n_fenetres, 3) : chaque condition de la regle prise seule."""
    return np.stack([sc[:, 0] > S1, sc[:, 1] < S2, sc[:, 2] > S3], axis=1)


falls = [s for s in seqs if s[1]]
adls = [s for s in seqs if not s[1]]

# ------------------------------------------------------------------ 1. ADL qui declenchent
print(f"Seuils : S1>{S1}  S2<{S2}  S3>{S3}   (sequences avec >=1 fenetre complete)\n")
print("1) ADL AVEC FAUSSE ALERTE")
print(f"{'sequence':28s} {'alertes':>9s} {'1ere (s)':>9s}   meilleure fenetre (s1, s2, s3)")
n_fa = 0
for vid, _, sc, st in adls:
    c = cond(sc)
    alert = c.all(axis=1)
    if not alert.any():
        continue
    n_fa += 1
    idx = np.where(alert)[0]
    best = idx[np.argmax(sc[idx, 0])]
    first = (st[idx[0]] + W) / FPS
    print(f"{vid[-26:]:28s} {len(idx):>4d}/{len(sc):<4d} {first:9.1f}   "
          f"({sc[best,0]:.0f}, {sc[best,1]:.2f}, {sc[best,2]:.0f})")
print(f"-> {n_fa}/{len(adls)} ADL avec alerte\n")

# ------------------------------------------------------------------ 2. quelle condition est permissive
print("2) % DE SEQUENCES OU CHAQUE CONDITION EST VRAIE AU MOINS UNE FOIS (condition seule)")
names = ["S1 vitesse tronc", "S2 tete->hanche", "S3 angle couche"]
print(f"{'':20s} {'chutes':>8s} {'ADL':>8s}")
for k in range(3):
    f_ = np.mean([cond(s[2])[:, k].any() for s in falls]) if falls else np.nan
    a_ = np.mean([cond(s[2])[:, k].any() for s in adls]) if adls else np.nan
    print(f"{names[k]:20s} {f_:8.0%} {a_:8.0%}")
f_ = np.mean([cond(s[2]).all(axis=1).any() for s in falls]) if falls else np.nan
a_ = np.mean([cond(s[2]).all(axis=1).any() for s in adls]) if adls else np.nan
print(f"{'LES 3 ENSEMBLE':20s} {f_:8.0%} {a_:8.0%}\n")
print("   Une condition vraie chez ~100% des ADL ne filtre rien.\n")

# ------------------------------------------------------------------ 3. distribution des scores par sequence
print("3) SCORE EXTREME PAR SEQUENCE (p10 / mediane / p90)")
print(f"{'':20s} {'chutes':>26s}   {'ADL':>26s}")
for k, (nm, fn) in enumerate(zip(names, (np.nanmax, np.nanmin, np.nanmax))):
    fv = [fn(s[2][:, k]) for s in falls]
    av = [fn(s[2][:, k]) for s in adls]
    q = lambda v: "  /  ".join(f"{x:7.1f}" for x in np.nanpercentile(v, [10, 50, 90]))
    print(f"{nm:20s} {q(fv):>26s}   {q(av):>26s}")