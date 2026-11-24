"""
features.py : SOURCE UNIQUE des calculs d'indicateurs.

Importé par les scripts d'entraînement (partie A) ET par l'Agent Vision (partie B),
pour éviter le décalage entraînement / production (train/serve skew).

Règle d'or : tout ce qui est calculé à l'image t n'utilise que les images <= t (causal).

Chaîne : load_keypoints -> mask_visibility -> ffill_causal -> torso_points / frame_features
(load_clean enchaîne les trois premières étapes).
"""
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

# ----------------------------------------------------------------------------
# Constantes et configuration
# ----------------------------------------------------------------------------
NOSE = 0
SH = [11, 12]   # épaules gauche / droite
HP = [23, 24]   # hanches gauche / droite

# L'ORDRE COMPTE : un décalage casse le modèle sans message d'erreur.
FEATURE_NAMES = ["trunk_angle", "head_hip", "hip_y", "bbox_ratio"]


def load_config(path=None):
    path = Path(path) if path else Path(__file__).with_name("config.yaml")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


CFG = load_config()


# ----------------------------------------------------------------------------
# 1. Chargement et nettoyage
# ----------------------------------------------------------------------------
def load_keypoints(path, width, height):
    """Charge un .npy (T, 33, 4) -> positions en pixels (T, 33, 2) et visibilité (T, 33)."""
    a = np.load(path).astype(np.float32)
    xy = a[..., :2] * [width, height]
    vis = a[..., 3]
    return xy, vis


def mask_visibility(xy, vis, vis_min=None):
    """Met NaN les points peu visibles (x et y ensemble)."""
    vis_min = CFG["vis_min"] if vis_min is None else vis_min
    xy = xy.copy()
    xy[vis < vis_min] = np.nan
    return xy


def ffill_causal(xy, k=None):
    """
    Recopie la dernière valeur connue pendant au plus k images d'affilée,
    puis laisse NaN (pose perdue). N'utilise que le passé : identique en direct.
    k = 0 : aucun remplissage.
    """
    k = CFG["k_gap"] if k is None else k
    if k <= 0:
        return xy.copy()
    T = xy.shape[0]
    df = pd.DataFrame(xy.reshape(T, -1)).ffill(limit=k)
    return df.to_numpy().reshape(xy.shape)


def load_clean(path, width, height, k=None, idx=None, work_fps=None):
    """Chargement + masque de visibilité + (rééchantillonnage) + remplissage causal."""
    xy, vis = load_keypoints(path, width, height)
    xy = mask_visibility(xy, vis)
    if idx is not None:                       # garder seulement les images à la cadence cible
        xy = xy[idx]
    if k is None and work_fps is not None:    # k_gap exprimé en secondes -> en images
        k = round(CFG["k_gap_s"] * work_fps)
    return ffill_causal(xy, k)

# ----------------------------------------------------------------------------
# 2. Tronc et usabilité
# ----------------------------------------------------------------------------
def torso_points(xy):
    """
    xy : positions déjà nettoyées (T, 33, 2).
    Renvoie milieu des épaules, milieu des hanches, longueur du tronc.
    .mean (et pas nanmean) : si un côté manque, le milieu est NaN au lieu d'être faux.
    """
    mid_sh = xy[:, SH].mean(axis=1)
    mid_hp = xy[:, HP].mean(axis=1)
    torso_len = np.linalg.norm(mid_sh - mid_hp, axis=1)
    return mid_sh, mid_hp, torso_len


def usable_mask(torso_len, min_px=None):
    """Image utilisable = tronc non NaN et plus long que min_px."""
    min_px = CFG["trunk_min_px"] if min_px is None else min_px
    return np.isfinite(torso_len) & (torso_len > min_px)


def longest_gap(missing):
    """Plus longue série consécutive de True dans un tableau booléen."""
    best = cur = 0
    for m in missing:
        cur = cur + 1 if m else 0
        best = max(best, cur)
    return best


# ----------------------------------------------------------------------------
# 3. Indicateurs par image (brique 2)
# ----------------------------------------------------------------------------
def trunk_angle(xy):
    """
    Angle du tronc par rapport à la verticale, en degrés : 0 = debout, 90 = couché.
    """
    mid_sh = xy[:, SH].mean(axis=1)
    mid_hp = xy[:, HP].mean(axis=1)
    v = mid_sh - mid_hp
    return np.degrees(np.arctan2(np.abs(v[:, 0]), -v[:, 1]))


def frame_features(xy, img_h):
    """
    Indicateurs par image, colonnes dans l'ordre de FEATURE_NAMES.
      trunk_angle : angle du tronc / verticale (deg)
      head_hip    : (y_hanches - y_nez) / longueur du tronc, sans unité (indépendant de la distance caméra)
      hip_y       : hauteur des hanches / hauteur image (0 = haut, 1 = bas)
      bbox_ratio  : largeur / hauteur de la boîte englobante des points visibles
    Les images à tronc inutilisable donnent NaN pour les indicateurs qui en dépendent.
    """
    mid_sh, mid_hp, L = torso_points(xy)
    ok = usable_mask(L)
    nose = xy[:, NOSE]

    angle = np.where(ok, trunk_angle(xy), np.nan)

    with np.errstate(divide="ignore", invalid="ignore"):
        head_hip = np.where(ok, (mid_hp[:, 1] - nose[:, 1]) / L, np.nan)
    hip_y = mid_hp[:, 1] / img_h

    with warnings.catch_warnings():     # images 100 % NaN : avertissement attendu
        warnings.simplefilter("ignore", category=RuntimeWarning)
        w = np.nanmax(xy[:, :, 0], axis=1) - np.nanmin(xy[:, :, 0], axis=1)
        h = np.nanmax(xy[:, :, 1], axis=1) - np.nanmin(xy[:, :, 1], axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(h > 1, w / h, np.nan)

    return pd.DataFrame(
        {"trunk_angle": angle, "head_hip": head_hip, "hip_y": hip_y, "bbox_ratio": ratio}
    )[FEATURE_NAMES]

def smooth_causal(x, fps, smooth_s):
    x = np.asarray(x, dtype=float)
    n = max(1, round(smooth_s * fps))
    s = pd.Series(x).rolling(n, min_periods=1).mean().to_numpy()
    return np.where(np.isnan(x), np.nan, s)

def speed(s, fps, lag_s):
    lag = max(1, round(lag_s * fps))
    v = np.full_like(s, np.nan)
    v[lag:] = (s[lag:] - s[:-lag]) / (lag / fps)
    return v

def temporal_features(F, fps, smooth_s, lag_s):
    out = {}
    for name in ["trunk_angle", "head_hip", "hip_y"]:
        s = smooth_causal(F[name].to_numpy(), fps, smooth_s)
        out["d_" + name] = speed(s, fps, lag_s)
    return pd.DataFrame(out, index=F.index)