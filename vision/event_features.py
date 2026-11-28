"""
event_features.py : mesures d'une alerte, calculées de la MÊME façon à l'export (pour P2) et dans l'agent.
Les 3 premiers champs portent les noms du CONTRAT MQTT v1.0 (section 4.1) ; les "extra_" n'en font pas partie.
X : (T15, 7) indicateurs de la vidéo (ordre ALL_FEATURES), e0 : indice de l'image où la fenêtre se termine (décision).
"""
import numpy as np
from features import ALL_FEATURES

IDX = {n: ALL_FEATURES.index(n) for n in ALL_FEATURES}


def _agg(fn, a):
    a = np.asarray(a, dtype=float)
    return float(fn(a)) if np.isfinite(a).any() else float("nan")


def event_features(X, e0, fps=15, T=30, horizon_s=2.0, sol_angle=60.0):
    pre = X[max(0, e0 - T + 1): e0 + 1]                       # la fenêtre qui a déclenché l'alerte
    post = X[e0 + 1: e0 + 1 + int(round(horizon_s * fps))]    # APRÈS l'alerte, plafonné à l'horizon
    out = {
        # --- champs du contrat ---
        "vitesse_descente": _agg(np.nanmax, pre[:, IDX["d_hip_y"]]),
        "duree_sol_s": float("nan"),
        "mouvement_apres_chute": float("nan"),
        # --- extras (analyse seulement) ---
        "extra_vitesse_tronc": _agg(np.nanmax, np.abs(pre[:, IDX["d_trunk_angle"]])),
        "extra_mouvement_tronc": float("nan"),
        "extra_nan_apres": 1.0,
        "extra_duree_observee": len(post) / fps,
    }
    if len(post):
        ang = post[:, IDX["trunk_angle"]]
        ok = np.isfinite(ang)
        out["extra_nan_apres"] = float(1 - ok.mean())
        if ok.any():
            out["duree_sol_s"] = float((ang[ok] >= sol_angle).sum() / fps)   # secondes au sol, <= horizon_s
        out["mouvement_apres_chute"] = _agg(np.nanmean, np.abs(post[:, IDX["d_hip_y"]]))
        out["extra_mouvement_tronc"] = _agg(np.nanmean, np.abs(post[:, IDX["d_trunk_angle"]]))
    return out