"""
eval_urfall_lstm.py : test EXTERNE du LSTM final sur UR Fall (niveau séquence, aucune annotation d'images).
Le modèle exporté (models/) est entraîné sur Le2i seulement. Le seuil est FIGÉ : rien n'est réglé sur UR Fall.

Mêmes fenêtres que eval_ur.py (30 images, pas 5, warmup 6) pour comparer à la baseline.
Séquence "avec alerte" = au moins une fenêtre avec confiance >= seuil.

Sorties :
  - affichage comparable à eval_ur.py (strict / évaluables)
  - urfall_sequences.csv   une ligne par séquence (confiance max, alerte, courte ou non)
  - events_urfall.csv      événements au même format que events_lstm.csv (source = urfall)
                           label = 0 : fausse alerte SÛRE (séquence normale)
                           label = -1 : séquence de chute, événement non annoté -> à NE PAS utiliser comme étiquette

Usage : python eval_urfall_lstm.py --model-dir models --thr 0.586
"""
import argparse
import glob
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from event_features import event_features

warnings.filterwarnings("ignore", category=RuntimeWarning)
W, STEP, WARM = 30, 5, 6


def load_model(model_dir):
    # >>> SEUL POINT À ADAPTER : comment LSTMModel charge le modèle exporté (poids, standardisation, seuil).
    from lstm_model import LSTMModel
    return LSTMModel(model_dir)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ur-dir", default="featuresUR15")
    ap.add_argument("--model-dir", default="models")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--thr", type=float, default=None, help="par défaut : seuil enregistré dans le modèle exporté")
    ap.add_argument("--cooldown", type=float, default=10.0)
    ap.add_argument("--horizon", type=float, default=2.0)
    ap.add_argument("--sol-angle", type=float, default=60.0)
    ap.add_argument("--out-events", default="events_urfall.csv")
    ap.add_argument("--out-seq", default="urfall_sequences.csv")
    a = ap.parse_args()

    fps = yaml.safe_load(open(a.config, encoding="utf-8"))["target_fps"]
    gap = a.cooldown * fps
    model = load_model(a.model_dir)
    if a.thr is None:
        a.thr = float(model.threshold)                              # seuil figé du modèle exporté
    assert model.cfg["T"] == W, f"le modèle attend des fenêtres de {model.cfg['T']} images, le script utilise {W}"

    seq_rows, ev_rows = [], []
    for f in sorted(glob.glob(str(Path(a.ur_dir) / "*.npz"))):
        d = np.load(f, allow_pickle=True)
        X, vid = d["X"], str(d["vid"])
        assert X.shape[1] == 7, f"{vid} : {X.shape[1]} colonnes au lieu de 7"
        is_fall = int(d["y"][0]) == 1
        n = len(X)
        starts = list(range(WARM, n - W + 1, STEP))
        court = len(starts) == 0                                   # pas de fenêtre complète de 30 images

        p = np.array([np.asarray(model.predict(X[s:s + W]), dtype=float).reshape(-1)[0] for s in starts])
        p = np.where(np.isfinite(p), p, 0.0)                        # fenêtre inexploitable = pas d'alerte
        e = np.array([s + W - 1 for s in starts])                   # image où l'agent décide

        events, last = [], None
        for i in range(len(p)):
            if p[i] < a.thr:
                continue
            if last is None or e[i] - last > gap:
                events.append(i)
            last = e[i]

        seq_rows.append({"video": vid, "video_type": "chute" if is_fall else "normale",
                         "n_images": n, "duree_s": round(n / fps, 2), "courte": int(court),
                         "n_fenetres": len(starts), "confiance_max": float(p.max()) if len(p) else np.nan,
                         "alerte": int(len(events) > 0), "n_evenements": len(events)})

        for k, i0 in enumerate(events):
            row = {"event_id": f"{vid}|final|{k}", "video": vid, "scene": "UR_Fall",
                   "video_type": "chute" if is_fall else "normale",
                   "t_alerte_s": round(e[i0] / fps, 2), "confiance": float(p[i0]),
                   "label": -1 if is_fall else 0, "seed": -1, "thr": a.thr, "source": "urfall"}
            row.update(event_features(X, int(e[i0]), fps, W, a.horizon, a.sol_angle))
            row["tronque"] = int(row["extra_duree_observee"] < a.horizon - 1e-6)
            ev_rows.append(row)

    sq = pd.DataFrame(seq_rows)
    sq.to_csv(a.out_seq, index=False)
    pd.DataFrame(ev_rows).to_csv(a.out_events, index=False)

    falls, norm = sq[sq.video_type == "chute"], sq[sq.video_type == "normale"]
    print(f"Seuil FIGÉ = {a.thr} (modèle entraîné sur Le2i seulement)\n")
    print(f"{'':30s} {'chutes détectées':>18s} {'normales avec alerte':>22s}")
    print(f"{'LSTM strict (courtes = rien)':30s} {int(falls.alerte.sum()):>12d}/{len(falls):<5d} "
          f"{int(norm.alerte.sum()):>16d}/{len(norm):<5d}")
    fe, ne = falls[falls.courte == 0], norm[norm.courte == 0]
    print(f"{'LSTM, séquences évaluables':30s} {int(fe.alerte.sum()):>12d}/{len(fe):<5d} "
          f"{int(ne.alerte.sum()):>16d}/{len(ne):<5d}")
    print(f"{'baseline (rappel, strict)':30s} {20:>12d}/{30:<5d} {20:>16d}/{40:<5d}")
    print(f"\nséquences courtes (sans fenêtre complète) : {int(sq.courte.sum())} "
          f"({int(falls.courte.sum())} chutes, {int(norm.courte.sum())} normales)")

    q = lambda v: "  /  ".join(f"{x:.2f}" for x in np.nanpercentile(v, [10, 50, 90])) if len(v) else "-"
    print("\nConfiance max par séquence (p10 / médiane / p90) :")
    print(f"  chutes  : {q(fe.confiance_max)}")
    print(f"  normales: {q(ne.confiance_max)}")

    ev = pd.DataFrame(ev_rows)
    n_fa = int(((ev.label == 0)).sum()) if len(ev) else 0
    h = norm.duree_s.sum() / 3600
    print(f"\n{n_fa} événements sur séquences normales ({h:.3f} h) -> indicatif seulement, séquences très courtes.")
    print(f"Écrit : {a.out_seq}, {a.out_events}")


if __name__ == "__main__":
    main()