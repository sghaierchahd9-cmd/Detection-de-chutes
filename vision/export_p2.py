"""
export_p2.py : tableau d'alertes pour P2 (une ligne par événement, probabilités hors échantillon du LOSO).
Usage : python export_p2.py --thr 0.5 --seed 0
"""
import argparse
from argparse import Namespace
from pathlib import Path
import numpy as np
import pandas as pd
import yaml
import re 
from data_utils import load_windows, load_splits
from event_features import event_features
from train import run_loso


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="windows.npz")
    ap.add_argument("--splits", default="splits/split_scenes.json")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--features-dir", default="features15")
    ap.add_argument("--out", default="events_pour_P2.csv")
    ap.add_argument("--thr", type=float, default=0.5, help="seuil pour DÉTECTER des candidats (plus bas que 0.8 : plus d'exemples)")
    ap.add_argument("--cooldown", type=float, default=10.0)
    ap.add_argument("--horizon", type=float, default=2.0)
    ap.add_argument("--sol-angle", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--pw-power", type=float, default=0.5)
    a = ap.parse_args()

    fps = yaml.safe_load(open(a.config, encoding="utf-8"))["target_fps"]
    data, split = load_windows(a.data), load_splits(a.splits)
    T = data["X"].shape[1]
    scene_of = dict(zip(data["vid"], data["scene"]))
    args = Namespace(hidden=32, epochs=60, patience=8, batch=64, lr=3e-3,
                     seed=a.seed, missing_flag=False, pw_power=a.pw_power)
    _, store = run_loso(data, split, args, verbose=False)      # probabilités hors échantillon
    p = np.concatenate([s[0] for s in store]); y = np.concatenate([s[1] for s in store])
    vid = np.concatenate([s[2] for s in store]); st = np.concatenate([s[3] for s in store])

    rows = []
    for v in np.unique(vid):
        m = np.where(vid == v)[0]
        m = m[np.argsort(st[m])]
        pv, yv, e = p[m], y[m], st[m] + T - 1 
        fname = re.sub(r"[^\w\-]", "_", v) + ".npz"          # même règle que build_features.py
        X = np.load(Path(a.features_dir) / fname, allow_pickle=True)["X"]                 # e : image où l'agent décide
        assert X.shape[0] > e.max(), f"{v} : start incompatible avec features15 ({X.shape[0]} images)"
        events, last = [], None
        for i in range(len(pv)):
            if pv[i] < a.thr:
                continue
            if last is None or e[i] - last > a.cooldown * fps:
                events.append({"i0": i, "vraie": False})
            events[-1]["vraie"] |= bool(yv[i] == 1)
            last = e[i]
        for ev in events:
            i0 = ev["i0"]
            row = {"video": v, "scene": scene_of[v],
                   "video_type": "chute" if (yv == 1).any() else "normale",
                   "t_alerte_s": round(e[i0] / fps, 2), "confiance": float(pv[i0]),
                   "label": int(ev["vraie"])}
            row.update(event_features(X, int(e[i0]), fps, T, a.horizon, a.sol_angle))
            rows.append(row)

    df = pd.DataFrame(rows)
    df.to_csv(a.out, index=False)
    print(f"{len(df)} événements écrits dans {a.out}")
    print(df.groupby(["video_type", "label"]).size())
    cols = ["confiance", "vitesse_descente", "duree_sol_s", "mouvement_apres_chute",
            "extra_vitesse_tronc", "extra_mouvement_tronc", "extra_nan_apres"]
    print(df.groupby("label")[cols].median().round(2))


if __name__ == "__main__":
    main()