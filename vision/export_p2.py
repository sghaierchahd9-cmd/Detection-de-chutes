"""
export_p2.py (v2) : livrables pour P2 (Vérification), à partir des probabilités hors échantillon du LOSO.

Produit 3 fichiers :
  - events_pour_P2.csv         une ligne par événement (alerte candidate)
  - duree_videos.csv           durée évaluée de chaque vidéo (pour les fausses alertes / heure)
  - meta_export_P2.json        paramètres, comptages, fausses alertes / heure

Usage :
  python export_p2.py --thr 0.2 --seeds 0 1 2 3 4
  python export_p2.py --thr 0.586 --seeds 0           # seuil de production
"""
import argparse
import json
import re
from argparse import Namespace
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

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
    ap.add_argument("--out-duree", default="duree_videos.csv")
    ap.add_argument("--out-meta", default="meta_export_P2.json")
    ap.add_argument("--thr", type=float, default=0.5,
                    help="seuil pour DÉTECTER des candidats (le seuil de production est 0.586)")
    ap.add_argument("--cooldown", type=float, default=10.0)
    ap.add_argument("--horizon", type=float, default=2.0)
    ap.add_argument("--sol-angle", type=float, default=60.0)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--pw-power", type=float, default=0.5)
    a = ap.parse_args()

    fps = yaml.safe_load(open(a.config, encoding="utf-8"))["target_fps"]
    data, split = load_windows(a.data), load_splits(a.splits)
    T = data["X"].shape[1]
    scene_of = dict(zip(data["vid"], data["scene"]))
    feat_cache = {}

    def get_X(v):
        if v not in feat_cache:
            fname = re.sub(r"[^\w\-]", "_", v) + ".npz"      # même règle que build_features.py
            feat_cache[v] = np.load(Path(a.features_dir) / fname, allow_pickle=True)["X"]
        return feat_cache[v]

    all_rows = []
    covered = {}          # vidéo -> (premier start, dernier start + T) en images, sur la dernière graine
    video_has_fall = {}

    for seed in a.seeds:
        args = Namespace(hidden=32, epochs=60, patience=8, batch=64, lr=3e-3,
                         seed=seed, missing_flag=False, pw_power=a.pw_power)
        _, store = run_loso(data, split, args, verbose=False)   # probabilités hors échantillon
        p = np.concatenate([s[0] for s in store]); y = np.concatenate([s[1] for s in store])
        vid = np.concatenate([s[2] for s in store]); st = np.concatenate([s[3] for s in store])

        for v in np.unique(vid):
            m = np.where(vid == v)[0]
            m = m[np.argsort(st[m])]
            pv, yv, e = p[m], y[m], st[m] + T - 1            # e : image où l'agent décide
            X = get_X(v)
            assert X.shape[0] > e.max(), f"{v} : start incompatible avec features15 ({X.shape[0]} images)"
            covered[v] = (int(st[m].min()), int(st[m].max()) + T)
            video_has_fall[v] = bool((yv == 1).any())

            events, last = [], None
            for i in range(len(pv)):
                if pv[i] < a.thr:
                    continue
                if last is None or e[i] - last > a.cooldown * fps:
                    events.append({"i0": i, "vraie": False})
                events[-1]["vraie"] |= bool(yv[i] == 1)
                last = e[i]

            for k, ev in enumerate(events):
                i0 = ev["i0"]
                row = {"event_id": f"{v}|s{seed}|{k}",
                       "video": v, "scene": scene_of[v],
                       "video_type": "chute" if video_has_fall[v] else "normale",
                       "t_alerte_s": round(e[i0] / fps, 2),
                       "confiance": float(pv[i0]),
                       "label": int(ev["vraie"]),
                       "seed": seed, "thr": a.thr, "source": "lstm_loso"}
                row.update(event_features(X, int(e[i0]), fps, T, a.horizon, a.sol_angle))
                all_rows.append(row)

    df = pd.DataFrame(all_rows)
    df.to_csv(a.out, index=False)

    # durée évaluée par vidéo (pour les fausses alertes / heure)
    dur = pd.DataFrame([{
        "video": v, "scene": scene_of[v],
        "video_type": "chute" if video_has_fall[v] else "normale",
        "n_images_features": int(get_X(v).shape[0]),
        "duree_video_s": round(get_X(v).shape[0] / fps, 2),
        "duree_evaluee_s": round((covered[v][1] - covered[v][0]) / fps, 2),
    } for v in sorted(covered)])
    dur.to_csv(a.out_duree, index=False)

    # fausses alertes / heure : événements label 0 sur vidéos NORMALES uniquement
    norm = dur[dur.video_type == "normale"]
    h_norm = norm.duree_evaluee_s.sum() / 3600
    fa_par_seed = {}
    for s in a.seeds:
        d = df[(df.seed == s) & (df.video_type == "normale") & (df.label == 0)]
        fa_par_seed[int(s)] = int(len(d))
    fa_moy = float(np.mean(list(fa_par_seed.values())))
    meta = {
        "thr": a.thr, "seeds": a.seeds, "cooldown_s": a.cooldown, "horizon_s": a.horizon,
        "sol_angle": a.sol_angle, "fps": fps, "fenetre": T,
        "n_evenements": int(len(df)),
        "comptage": {f"{vt}/{lb}": int(n) for (vt, lb), n in df.groupby(["video_type", "label"]).size().items()},
        "videos_normales": int(len(norm)), "heures_normales_evaluees": round(h_norm, 4),
        "fausses_alertes_normales_par_seed": fa_par_seed,
        "fausses_alertes_par_heure_moyenne": round(fa_moy / h_norm, 2) if h_norm > 0 else None,
    }
    json.dump(meta, open(a.out_meta, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    print(f"{len(df)} événements écrits dans {a.out}")
    print(df.groupby(["video_type", "label"]).size())
    print(f"{len(norm)} vidéos normales, {h_norm:.3f} h évaluées -> "
          f"{meta['fausses_alertes_par_heure_moyenne']} fausses alertes / heure (thr={a.thr})")
    cols = ["confiance", "vitesse_descente", "duree_sol_s", "mouvement_apres_chute",
            "extra_vitesse_tronc", "extra_mouvement_tronc", "extra_nan_apres"]
    print(df.groupby("label")[cols].median().round(2))
    if df["duree_sol_s"].nunique() <= 2:
        print("ATTENTION : duree_sol_s a très peu de valeurs distinctes (saturée par --horizon ?)")


if __name__ == "__main__":
    main()