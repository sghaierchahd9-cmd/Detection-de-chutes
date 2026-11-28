"""
export_p2.py (v3) : livrables pour P2 (Vérification). Le LSTM n'est PAS modifié.

Deux tables, à ne jamais confondre :
  - events_lstm.csv        les alertes réelles du LSTM (probabilités hors échantillon, LOSO), au seuil de
                           production. C'est CE QUE P2 RECEVRA EN VRAI : seule table d'évaluation.
  - events_complement.csv  négatifs échantillonnés dans les vidéos normales (les "presque alertes" : fenêtres
                           à plus forte probabilité restées sous le seuil). Pour ENTRAÎNER seulement.
Plus :
  - duree_videos.csv       durée évaluée par vidéo (fausses alertes / heure)
  - meta_export_P2.json    paramètres, comptages, fausses alertes / heure, chutes détectées

Usage :
  python export_p2.py                                  # thr 0.586, graine 0, 5 négatifs / vidéo normale
  python export_p2.py --seeds 0 1 2 3 4 --n-neg 5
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


def detect_events(pv, yv, e, thr, gap):
    """Regroupe les fenêtres >= thr en événements (même logique que le cooldown de l'agent)."""
    events, last = [], None
    for i in range(len(pv)):
        if pv[i] < thr:
            continue
        if last is None or e[i] - last > gap:
            events.append({"i0": i, "vraie": False})
        events[-1]["vraie"] |= bool(yv[i] == 1)
        last = e[i]
    return events


def sample_negatives(pv, yv, e, thr, gap, n, taken_e):
    """n fenêtres normales (y == 0) sous le seuil, par probabilité décroissante, espacées d'au moins `gap`
    images entre elles et des alertes LSTM déjà retenues (taken_e)."""
    cand = [i for i in range(len(pv)) if yv[i] == 0 and pv[i] < thr]
    cand.sort(key=lambda i: -pv[i])
    chosen = []
    for i in cand:
        if any(abs(e[i] - e[j]) <= gap for j in chosen):
            continue
        if any(abs(e[i] - t) <= gap for t in taken_e):
            continue
        chosen.append(i)
        if len(chosen) >= n:
            break
    return chosen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="windows.npz")
    ap.add_argument("--splits", default="splits/split_scenes.json")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--features-dir", default="features15")
    ap.add_argument("--out-lstm", default="events_lstm.csv")
    ap.add_argument("--out-compl", default="events_complement.csv")
    ap.add_argument("--out-duree", default="duree_videos.csv")
    ap.add_argument("--out-meta", default="meta_export_P2.json")
    ap.add_argument("--thr", type=float, default=0.586, help="seuil de production du modèle exporté")
    ap.add_argument("--n-neg", type=int, default=5, help="négatifs échantillonnés par vidéo normale et par graine")
    ap.add_argument("--cooldown", type=float, default=10.0)
    ap.add_argument("--horizon", type=float, default=2.0)
    ap.add_argument("--sol-angle", type=float, default=60.0)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0])
    ap.add_argument("--pw-power", type=float, default=0.5)
    a = ap.parse_args()

    fps = yaml.safe_load(open(a.config, encoding="utf-8"))["target_fps"]
    data, split = load_windows(a.data), load_splits(a.splits)
    T = data["X"].shape[1]
    gap = a.cooldown * fps
    scene_of = dict(zip(data["vid"], data["scene"]))
    feat_cache = {}

    def get_X(v):
        if v not in feat_cache:
            fname = re.sub(r"[^\w\-]", "_", v) + ".npz"      # même règle que build_features.py
            feat_cache[v] = np.load(Path(a.features_dir) / fname, allow_pickle=True)["X"]
        return feat_cache[v]

    def make_row(v, seed, eid, X, e_i, p_i, label, source, vtype):
        row = {"event_id": eid, "video": v, "scene": scene_of[v], "video_type": vtype,
               "t_alerte_s": round(e_i / fps, 2), "confiance": float(p_i), "label": int(label),
               "seed": seed, "thr": a.thr, "source": source}
        row.update(event_features(X, int(e_i), fps, T, a.horizon, a.sol_angle))
        row["tronque"] = int(row["extra_duree_observee"] < a.horizon - 1e-6)   # vidéo finie avant la fin de l'horizon
        return row

    lstm_rows, compl_rows = [], []
    covered, has_fall = {}, {}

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
            has_fall[v] = bool((yv == 1).any())
            vtype = "chute" if has_fall[v] else "normale"

            events = detect_events(pv, yv, e, a.thr, gap)
            for k, ev in enumerate(events):
                i0 = ev["i0"]
                lstm_rows.append(make_row(v, seed, f"{v}|s{seed}|{k}", X, e[i0], pv[i0],
                                          ev["vraie"], "lstm_loso", vtype))

            if not has_fall[v]:                              # négatifs échantillonnés : vidéos normales seulement
                taken = [e[ev["i0"]] for ev in events]
                for k, i in enumerate(sample_negatives(pv, yv, e, a.thr, gap, a.n_neg, taken)):
                    compl_rows.append(make_row(v, seed, f"{v}|s{seed}|n{k}", X, e[i], pv[i],
                                               0, "echantillon", vtype))

    df = pd.DataFrame(lstm_rows)
    dc = pd.DataFrame(compl_rows)
    df.to_csv(a.out_lstm, index=False)
    dc.to_csv(a.out_compl, index=False)

    dur = pd.DataFrame([{
        "video": v, "scene": scene_of[v],
        "video_type": "chute" if has_fall[v] else "normale",
        "n_images_features": int(get_X(v).shape[0]),
        "duree_video_s": round(get_X(v).shape[0] / fps, 2),
        "duree_evaluee_s": round((covered[v][1] - covered[v][0]) / fps, 2),
    } for v in sorted(covered)])
    dur.to_csv(a.out_duree, index=False)

    # fausses alertes / heure et chutes détectées (événements LSTM uniquement)
    norm = dur[dur.video_type == "normale"]
    h_norm = norm.duree_evaluee_s.sum() / 3600
    fa, det, manq = {}, {}, {}
    fall_videos = sorted(dur[dur.video_type == "chute"].video)
    for s in a.seeds:
        d = df[df.seed == s]
        fa[int(s)] = int(((d.video_type == "normale") & (d.label == 0)).sum())
        ok = set(d[d.label == 1].video)
        det[int(s)] = int(len(ok))
        manq[int(s)] = [v for v in fall_videos if v not in ok]
    fa_moy = float(np.mean(list(fa.values())))
    meta = {
        "thr": a.thr, "seeds": a.seeds, "cooldown_s": a.cooldown, "horizon_s": a.horizon,
        "sol_angle": a.sol_angle, "fps": fps, "fenetre": T, "n_neg_par_video": a.n_neg,
        "n_evenements_lstm": int(len(df)), "n_negatifs_echantillonnes": int(len(dc)),
        "comptage_lstm": {f"{vt}/{lb}": int(n) for (vt, lb), n in df.groupby(["video_type", "label"]).size().items()},
        "videos_normales": int(len(norm)), "heures_normales_evaluees": round(h_norm, 4),
        "fausses_alertes_normales_par_seed": fa,
        "fausses_alertes_par_heure_moyenne": round(fa_moy / h_norm, 2) if h_norm > 0 else None,
        "videos_avec_chute": len(fall_videos), "chutes_detectees_par_seed": det,
        "chutes_manquees_par_seed": manq,
    }
    json.dump(meta, open(a.out_meta, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    print(f"{len(df)} événements LSTM -> {a.out_lstm} ; {len(dc)} négatifs échantillonnés -> {a.out_compl}")
    print(df.groupby(["video_type", "label"]).size())
    print(f"chutes détectées par graine : {det} / {len(fall_videos)}")
    print(f"{len(norm)} vidéos normales, {h_norm:.3f} h évaluées -> "
          f"{meta['fausses_alertes_par_heure_moyenne']} fausses alertes / heure (thr={a.thr})")
    cols = ["confiance", "vitesse_descente", "duree_sol_s", "mouvement_apres_chute",
            "extra_vitesse_tronc", "extra_mouvement_tronc", "extra_nan_apres"]
    both = pd.concat([df, dc], ignore_index=True)
    print(both.groupby(["source", "label"])[cols].median().round(2))
    if both["duree_sol_s"].nunique() <= 3:
        print("ATTENTION : duree_sol_s a très peu de valeurs distinctes (plafonnée par --horizon).")
    n_tronq = int((both["extra_duree_observee"] < a.horizon - 1e-6).sum())
    if n_tronq:
        print(f"ATTENTION : {n_tronq} événements ont moins de {a.horizon}s d'observation après l'alerte (fin de vidéo).")


if __name__ == "__main__":
    main()