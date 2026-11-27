"""
Test de cohérence entraînement / agent (étape 6a).

Vérifie que calculer les indicateurs sur TOUTE la vidéo (comme build_features.py)
donne les mêmes valeurs que les calculer IMAGE PAR IMAGE (comme l'agent).

Usage :
    python test_coherence.py                                  # données synthétiques (toujours possible)
    python test_coherence.py points.npy 640 480               # une vraie vidéo : fichier (T,33,4), largeur, hauteur
    python test_coherence.py points.npy 640 480 --fps 25      # idem, rééchantillonné comme build_features.py (recommandé)
    python test_coherence.py points.npy 640 480 --step 2      # alternative simple : garder 1 image sur 2
"""
import argparse
import tempfile
from pathlib import Path

import numpy as np

import features as ft

CFG = ft.CFG


def make_synthetic(T=320, seed=0):
    """Squelette simplifié (T, 33, 4) : tronc qui bascule + pertes de détection (courtes et longues)."""
    rng = np.random.default_rng(seed)
    a = np.zeros((T, 33, 4), dtype=np.float32)
    a[..., :2] = rng.uniform(0.2, 0.8, size=(T, 33, 2))
    t = np.arange(T)
    theta = np.where(t < 150, 5 + 3 * np.sin(t / 7), np.clip(5 + (t - 150) * 6, 0, 95))   # chute vers t=150
    th = np.radians(theta)
    hip = np.stack([0.5 + 0.05 * np.sin(t / 20), 0.6 + 0.002 * np.clip(t - 150, 0, 60)], axis=1)
    L = 0.25
    up = np.stack([np.sin(th), -np.cos(th)], axis=1)
    sh = hip + L * up
    for j, off in ((23, -0.04), (24, 0.04)):
        a[:, j, :2] = hip + [off, 0]
    for j, off in ((11, -0.05), (12, 0.05)):
        a[:, j, :2] = sh + [off, 0]
    a[:, 0, :2] = sh + 0.1 * up
    a[..., 3] = 0.95
    miss = rng.random(T) < 0.06                                   # pertes isolées
    for start, ln in ((40, 2), (90, 6), (200, 3), (260, 10)):     # séries : courtes (<= k) et longues (> k)
        miss[start:start + ln] = True
    a[miss, :, 3] = 0.0                                           # image perdue
    partial = rng.random(T) < 0.1
    a[partial, 0, 3] = 0.0                                        # nez perdu seul
    return a


def check(a, w, h, idx=None, fps=None):
    fps = CFG["target_fps"] if fps is None else fps
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "kp.npy"
        np.save(p, a)

        # --- hors ligne : exactement la chaîne de build_features.py
        xy = ft.load_clean(p, w, h, idx=idx, work_fps=fps)
        X_off = ft.compute_features(xy, h, fps)

    # --- en direct : image par image, comme l'agent
    a32 = a.astype(np.float32)
    frames = a32 if idx is None else a32[idx]
    sf = ft.StreamingFeatures(h, fps)
    rows = [sf.update(fr[:, :2] * [w, h], fr[:, 3]) for fr in frames]
    X_on = np.stack(rows)

    # 1. ordre et forme des colonnes
    assert list(X_off.columns) == ft.ALL_FEATURES, "ordre des colonnes hors ligne différent de ALL_FEATURES"
    assert X_off.shape[1] == ft.N_FEATURES == 7
    assert X_on.shape == X_off.shape, f"formes différentes : {X_on.shape} vs {X_off.shape}"
    X_off = X_off.to_numpy()

    # 2. mêmes NaN aux mêmes endroits
    nan_diff = np.isnan(X_on) != np.isnan(X_off)
    assert not nan_diff.any(), f"NaN différents : {nan_diff.sum()} cases (colonnes {np.where(nan_diff.any(0))[0]})"

    # 3. mêmes valeurs
    ok = np.allclose(X_on, X_off, atol=1e-4, rtol=1e-5, equal_nan=True)
    err = np.nanmax(np.abs(X_on - X_off))
    assert ok, f"valeurs différentes, écart max = {err:.3g}"

    # 4. les premières images n'ont pas de vitesse valide (warmup = lag)
    lag = sf.lag
    assert np.isnan(X_on[:lag, 4:]).all(), "des vitesses valides avant le warmup"

    # 5. la fenêtre de l'agent = la tranche correspondante du calcul hors ligne
    sf.reset()
    for fr in frames:
        sf.update(fr[:, :2] * [w, h], fr[:, 3])
    win = sf.window()
    W = CFG["window"]
    assert win is not None and win.shape == (W, ft.N_FEATURES)
    assert np.allclose(win, X_off[-W:], atol=1e-4, rtol=1e-5, equal_nan=True), "fenêtre agent != tranche hors ligne"

    print(f"OK : {len(frames)} images, {ft.N_FEATURES} colonnes, écart max {err:.2g}, "
          f"NaN : {np.isnan(X_off).mean():.1%} des valeurs")

def test_subsampler():
    from prepare import resample_indices
    for fps in (25, 30, 60, 24):
        T = 500
        off = [int(i) for i in resample_indices(T, fps, CFG["target_fps"])]
        sub = ft.FrameSubsampler(fps)
        on = [n for n in range(T) if sub.keep()]
        assert on[:len(off)] == off, f"{fps} fps : sélections différentes"
        assert len(on) - len(off) in (0, 1), f"{fps} fps : {len(off)} vs {len(on)} images"
    print("OK : FrameSubsampler == resample_indices (à l'image de queue près)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("npy", nargs="?")
    ap.add_argument("width", nargs="?", type=int)
    ap.add_argument("height", nargs="?", type=int)
    ap.add_argument("--fps", type=float, help="fps de la vidéo d'origine : rééchantillonne comme build_features.py")
    ap.add_argument("--step", type=int, default=1, help="garder 1 image sur N (ex. 2 : 30 fps -> 15 fps)")
    args = ap.parse_args()

    if args.npy is None:
        for seed in range(3):
            print(f"synthétique, graine {seed} :", end=" ")
            check(make_synthetic(seed=seed), 640, 480)
            test_subsampler()
    else:
        a = np.load(args.npy)
        if args.fps:
            from prepare import resample_indices          # le même rééchantillonnage que build_features.py
            idx = resample_indices(len(a), args.fps, CFG["target_fps"])
        else:
            idx = np.arange(0, len(a), args.step) if args.step > 1 else None
        print(f"{args.npy} :", end=" ")
        check(a, args.width, args.height, idx=idx)
