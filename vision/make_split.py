"""
Génère splits/split_scenes.json : le découpage FIGÉ du projet .

Protocole : leave-one-scene-out (LOSO). Pour chaque scène laissée de côté (test), les vidéos des
autres scènes sont réparties en train et validation interne. La validation est découpée PAR VIDÉO
(jamais par fenêtre : les fenêtres voisines se chevauchent sur 25 images sur 30), de façon stratifiée
(chutes / normales), avec une graine fixe.

Usage : python make_splits.py windows.npz [--out splits/split_scenes.json] [--seed 0] [--val-frac 0.2]
"""
import argparse
import json
from pathlib import Path

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("windows", nargs="?", default="windows.npz")
ap.add_argument("--out", default="splits/split_scenes.json")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--val-frac", type=float, default=0.2)
args = ap.parse_args()

d = np.load(args.windows, allow_pickle=True)
y, vid, scene = d["y"], d["vid"].astype(str), d["scene"].astype(str)

vids = sorted(set(vid))
scene_of = {v: scene[vid == v][0] for v in vids}
# une vidéo "chute" contient au moins une fenêtre positive ou ambiguë (les normales n'ont que des 0)
is_fall = {v: bool((y[vid == v] != 0).any()) for v in vids}
scenes = sorted(set(scene))

folds = []
for i, sc in enumerate(scenes):
    rng = np.random.default_rng([args.seed, i])
    test_v = [v for v in vids if scene_of[v] == sc]
    pool = [v for v in vids if scene_of[v] != sc]
    val = []
    for flag in (True, False):
        grp = [v for v in pool if is_fall[v] == flag]
        if grp:
            n = max(1, round(args.val_frac * len(grp)))
            val += [str(v) for v in rng.choice(grp, size=n, replace=False)]
    val = sorted(val)
    train = sorted(set(pool) - set(val))
    folds.append({"test_scene": sc, "train_scenes": [s for s in scenes if s != sc],
                  "train_videos": train, "val_videos": val, "test_videos": test_v})

out = {
    "protocole": "leave-one-scene-out ; validation interne par video (stratifiee chute/normale) ; fenetres ambigues (y=-1) a exclure",
    "windows_file": Path(args.windows).name,
    "n_windows": int(len(y)),
    "smooth_s": float(d["smooth_s"]) if "smooth_s" in d.files else None,
    "seed": args.seed, "val_frac": args.val_frac,
    "scenes": scenes,
    "videos": {v: {"scene": scene_of[v], "chute": is_fall[v]} for v in vids},
    "folds": folds,
}
Path(args.out).parent.mkdir(parents=True, exist_ok=True)
Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

print(f"{args.out} écrit : {len(vids)} vidéos, {len(scenes)} folds")
print(f"{'test':16s} {'train':>6s} {'val':>5s} {'test':>5s}   val : chutes / normales")
for f in folds:
    nv_f = sum(is_fall[v] for v in f["val_videos"]); nv_n = len(f["val_videos"]) - nv_f
    print(f"{f['test_scene']:16s} {len(f['train_videos']):6d} {len(f['val_videos']):5d} {len(f['test_videos']):5d}   {nv_f} / {nv_n}")