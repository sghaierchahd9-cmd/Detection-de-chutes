"""
fa_rate.py : fausses alertes par heure du LSTM, à partir des probabilités HORS ÉCHANTILLON du LOSO.

Usage :
    python fa_rate.py --seeds 0 1 2 3 4 --thr 0.8 --cooldown 10
"""
import argparse
from argparse import Namespace
import numpy as np
import pandas as pd
import yaml

from data_utils import load_windows, load_splits
from train import run_loso


def video_events(t_end, alert, y, cooldown_s):
    """Fusionne les fenêtres en alerte en événements. Retourne une liste de bool (True = vraie alerte)."""
    order = np.argsort(t_end)
    t_end, alert, y = t_end[order], alert[order], y[order]
    groups, last = [], None
    for t, al, yy in zip(t_end, alert, y):
        if not al:
            continue
        if last is None or t - last > cooldown_s:
            groups.append(False)          # nouvel événement
        groups[-1] = groups[-1] or (yy == 1)
        last = t
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="windows.npz")
    ap.add_argument("--splits", default="splits/split_scenes.json")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--thr", type=float, default=0.8)
    ap.add_argument("--cooldown", type=float, default=10.0, help="secondes entre deux alertes distinctes")
    a = ap.parse_args()

    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    fps = cfg["target_fps"]
    meta = pd.read_csv(f"{cfg['data_dir']}/metadata.csv").set_index("id")["duration_s"]

    data, split = load_windows(a.data), load_splits(a.splits)
    T = data["X"].shape[1]                                   # 30 images par fenêtre
    args = Namespace(hidden=32, epochs=60, patience=8, batch=64, lr=3e-3,
                     seed=0, missing_flag=False)

    rows = []
    for s in a.seeds:
        args.seed = s
        _, store = run_loso(data, split, args, verbose=False)
        p = np.concatenate([x[0] for x in store])
        y = np.concatenate([x[1] for x in store])
        vid = np.concatenate([x[2] for x in store])
        start = np.concatenate([x[3] for x in store])
        t_end = (start + T) / fps                            # instant où l'agent décide

        fa_n = fa_all = 0
        n_norm_alert = 0
        dur_n = dur_all = 0.0
        for v in np.unique(vid):
            m = vid == v
            ev = video_events(t_end[m], p[m] >= a.thr, y[m], a.cooldown)
            n_false = sum(1 for e in ev if not e)
            if v not in meta.index:
                raise KeyError(f"vidéo {v!r} absente de metadata.csv (colonne id) : vérifier le format des identifiants")
            dur = float(meta[v])
            normal = not (y[m] == 1).any()
            fa_all += n_false; dur_all += dur
            if normal:
                fa_n += n_false; dur_n += dur
                n_norm_alert += n_false > 0
        rows.append((fa_n / (dur_n / 3600), fa_all / (dur_all / 3600),
                     fa_n, n_norm_alert, dur_n / 60, dur_all / 60))
        print(f"graine {s}: normales seules {rows[-1][0]:.1f} fausses alertes/h "
              f"({fa_n} événements, {n_norm_alert} vidéos) | toutes vidéos {rows[-1][1]:.1f}/h")

    r = np.array(rows)
    print("-" * 70)
    print(f"seuil {a.thr}, cooldown {a.cooldown:.0f} s, {len(a.seeds)} graines")
    print(f"durée vidéos normales : {r[0, 4]:.1f} min | toutes vidéos : {r[0, 5]:.1f} min")
    print(f"fausses alertes/h (normales seules) : {r[:, 0].mean():.1f} ± {r[:, 0].std():.1f}")
    print(f"fausses alertes/h (toutes vidéos)   : {r[:, 1].mean():.1f} ± {r[:, 1].std():.1f}")


if __name__ == "__main__":
    main()