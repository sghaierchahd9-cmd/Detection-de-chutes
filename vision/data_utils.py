"""
data_utils.py : outils pour entraîner et évaluer le modèle avec le MÊME protocole que la baseline.

    from data_utils import load_windows, load_splits, fold_indices, Standardizer, class_weights, protocol_metrics

    data  = load_windows("windows.npz")
    split = load_splits("splits/split_scenes.json")
    for fold in split["folds"]:
        idx = fold_indices(data, split, fold["test_scene"])      # idx["train"], idx["val"], idx["test"]
        std = Standardizer().fit(data["X"][idx["train"]])        # statistiques calculées sur le TRAIN seulement
        Xtr = std.transform(data["X"][idx["train"]])             # NaN -> 0 après standardisation
        ...
        res = protocol_metrics(pred_bool, data["y"][idx["test"]], data["vid"][idx["test"]])
"""
import json
import warnings
from pathlib import Path

import numpy as np

from features import ALL_FEATURES, N_FEATURES


def load_windows(path="windows.npz"):
    d = np.load(path, allow_pickle=True)
    if "feature_names" in d.files:
        assert list(d["feature_names"]) == ALL_FEATURES, "ordre des colonnes différent de ALL_FEATURES"
    data = {k: d[k] for k in ("X", "y", "vid", "scene", "start", "nan_frac")}
    data["vid"], data["scene"] = data["vid"].astype(str), data["scene"].astype(str)
    assert data["X"].ndim == 3 and data["X"].shape[2] == N_FEATURES, f"forme inattendue : {data['X'].shape}"
    data["smooth_s"] = float(d["smooth_s"]) if "smooth_s" in d.files else None
    return data


def load_splits(path="splits/split_scenes.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fold_indices(data, split, test_scene):
    """Indices des fenêtres train / val / test pour un fold LOSO. Les ambiguës (y = -1) sont exclues partout."""
    fold = next(f for f in split["folds"] if f["test_scene"] == test_scene)
    keep = data["y"] >= 0
    pick = lambda vids: np.where(np.isin(data["vid"], vids) & keep)[0]
    return {"train": pick(fold["train_videos"]), "val": pick(fold["val_videos"]), "test": pick(fold["test_videos"])}


class Standardizer:
    """Moyenne / écart-type PAR INDICATEUR, calculés sur le train seulement, sauvegardés et réutilisés par l'agent."""

    def __init__(self, mean=None, std=None, names=None):
        self.mean, self.std, self.names = mean, std, names

    def fit(self, X):
        flat = X.reshape(-1, X.shape[-1])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=RuntimeWarning)
            self.mean = np.nanmean(flat, axis=0)
            std = np.nanstd(flat, axis=0)
        self.std = np.where(np.isfinite(std) & (std > 1e-6), std, 1.0)
        self.mean = np.where(np.isfinite(self.mean), self.mean, 0.0)
        self.names = list(ALL_FEATURES)
        return self

    def transform(self, X, add_missing_flag=False):
        """(…, 7) -> (…, 7) standardisé, NaN remplacés par 0. Avec add_missing_flag : (…, 14) (7 masques de valeurs manquantes)."""
        Z = (np.asarray(X, dtype=np.float64) - self.mean) / self.std
        miss = np.isnan(Z)
        Z = np.where(miss, 0.0, Z)
        if add_missing_flag:
            Z = np.concatenate([Z, miss.astype(np.float64)], axis=-1)
        return Z.astype(np.float32)

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"names": self.names, "mean": self.mean.tolist(), "std": self.std.tolist()}, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path):
        j = json.loads(Path(path).read_text(encoding="utf-8"))
        assert j["names"] == ALL_FEATURES, "standardiseur sauvegardé avec un autre ordre de colonnes"
        return cls(np.array(j["mean"]), np.array(j["std"]), j["names"])


def class_weights(y):
    """Poids de classes pour la perte (y : 0/1). Environ 1 positive pour 5,5 négatives dans Le2i."""
    y = np.asarray(y); n = len(y); n1 = int((y == 1).sum()); n0 = n - n1
    return {0: n / (2 * n0), 1: n / (2 * n1)}


def prf(pred, true):
    tp = int((pred & true).sum()); fp = int((pred & ~true).sum()); fn = int((~pred & true).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f, tp, fp, fn


def protocol_metrics(pred, y, vid):
    """
    Les 3 mesures du protocole (identiques à baseline.py), sur un ensemble de fenêtres :
      - P / R / F1 par fenêtre (ambiguës exclues),
      - chutes détectées : une chute est détectée si au moins une de ses fenêtres positives est en alerte,
      - vidéos normales avec au moins une alerte.
    pred : booléens (alerte oui/non), y : étiquettes (-1, 0, 1), vid : identifiants de vidéo.
    """
    pred, y, vid = np.asarray(pred, bool), np.asarray(y), np.asarray(vid)
    keep = y >= 0
    p, r, f, tp, fp, fn = prf(pred[keep], y[keep] == 1)
    fall_vids = np.unique(vid[y == 1])
    det = sum(bool(pred[(vid == v) & (y == 1)].any()) for v in fall_vids)
    normal_vids = [v for v in np.unique(vid[keep]) if v not in set(fall_vids)]
    fa = sum(bool(pred[(vid == v) & keep].any()) for v in normal_vids)
    return {"P": p, "R": r, "F1": f, "chutes_detectees": det, "chutes": len(fall_vids),
            "normales_avec_alerte": fa, "normales": len(normal_vids)}