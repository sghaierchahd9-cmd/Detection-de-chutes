import numpy as np

def resample_indices(T, fps, target_fps):
    """Numéros des images natives à garder pour obtenir target_fps."""
    n = int((T - 1) / fps * target_fps) + 1
    idx = np.round(np.arange(n) * fps / target_fps).astype(int)
    return np.clip(idx, 0, T - 1)

def frame_labels(r, T, idx):
    """Étiquette 0/1 par image à la cadence cible (r = ligne de metadata.csv)."""
    lab = np.zeros(T, dtype=int)
    if r.label == "fall":
        e = min(int(r.fall_end), T - 1)
        lab[int(r.fall_start): e + 1] = 1
    return lab[idx]