"""
diagnostic_fa.py : qui déclenche les fausses alertes ? + effet d'une règle de persistance (k fenêtres consécutives).
Usage : python diagnostic_fa.py --thr 0.8 --seeds 0 1 2 3 4
"""
import argparse
from argparse import Namespace
import numpy as np

from data_utils import load_windows, load_splits, protocol_metrics
from train import run_loso


def persist(p, k):
    """Alerte si les k dernières fenêtres (ordre temporel) sont toutes >= seuil : minimum glissant sur k."""
    if k == 1:
        return p
    out = np.full(len(p), -1.0)
    for i in range(k - 1, len(p)):
        out[i] = p[i - k + 1:i + 1].min()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="windows.npz")
    ap.add_argument("--splits", default="splits/split_scenes.json")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--thr", type=float, default=0.8)
    a = ap.parse_args()

    data, split = load_windows(a.data), load_splits(a.splits)
    nf = {(v, int(s)): float(n) for v, s, n in zip(data["vid"], data["start"], data["nan_frac"])}
    scene_of = dict(zip(data["vid"], data["scene"]))
    args = Namespace(hidden=32, epochs=60, patience=8, batch=64, lr=3e-3, seed=0, missing_flag=False)

    res_k = {1: [], 2: [], 3: []}
    for s in a.seeds:
        args.seed = s
        _, store = run_loso(data, split, args, verbose=False)
        p = np.concatenate([x[0] for x in store]); y = np.concatenate([x[1] for x in store])
        vid = np.concatenate([x[2] for x in store]); st = np.concatenate([x[3] for x in store])

        # --- (1) diagnostic, graine 0 seulement ---
        if s == a.seeds[0]:
            print(f"Vidéos normales avec alerte (graine {s}, seuil {a.thr}) :")
            for v in np.unique(vid):
                m = vid == v
                if (y[m] == 1).any() or not (p[m] >= a.thr).any():
                    continue
                o = np.argsort(st[m]); pm, sm = p[m][o], st[m][o]
                al = pm >= a.thr
                nan_al = np.mean([nf[(v, int(t))] for t in sm[al]])
                print(f"  {v:<34} {scene_of[v]:<14} fenêtres {len(pm):>3} | en alerte {al.sum():>2} "
                      f"| p max {pm.max():.2f} | nan_frac moyen des alertes {nan_al:.2f}")

        # --- (2) règle de persistance k = 1, 2, 3 ---
        for k in res_k:
            pred = np.zeros(len(p), bool)
            for v in np.unique(vid):
                idx = np.where(vid == v)[0]
                idx = idx[np.argsort(st[idx])]
                pred[idx] = persist(p[idx], k) >= a.thr
            res_k[k].append(protocol_metrics(pred, y, vid))

    print("-" * 70)
    print(f"Persistance (seuil {a.thr}, moyenne sur {len(a.seeds)} graines) :")
    for k, rs in res_k.items():
        print(f"  k={k} (délai +{(k - 1) * 0.33:.2f} s) : F1={np.mean([r['F1'] for r in rs]):.3f} "
              f"| chutes {np.mean([r['chutes_detectees'] for r in rs]):.1f}/96 "
              f"| normales avec alerte {np.mean([r['normales_avec_alerte'] for r in rs]):.1f}/31")


if __name__ == "__main__":
    main()