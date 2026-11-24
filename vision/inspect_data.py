# inspect_data.py
import pandas as pd
import numpy as np

meta = pd.read_csv("./fall_keypoints/metadata.csv")

# Q1 / Q2 : fall_start / fall_end selon dataset et label
print(meta.groupby(["dataset", "label"])[["fall_start", "fall_end"]]
          .agg(["count", "min", "max"]))

# Q2 : les annotations (0, 0)
print(meta[(meta.fall_start == 0) & (meta.fall_end == 0)][["id", "scene", "label"]].head())

# Q3 : contenu des 4 colonnes sur une vidéo
row = meta[meta.kp_file.notna()].iloc[0]
if row.kp_file:
    kp = np.load(f"./fall_keypoints/{row.kp_file}")
    print(kp.shape, kp.dtype)
    print("min/max par colonne :", kp.reshape(-1, 4).min(0), kp.reshape(-1, 4).max(0))
    print("épaule gauche (idx 11), 3 premières images :\n", kp[:3, 11, :])
ok = meta[meta.kp_file.notna()].copy()
ok["T"] = [np.load(p, mmap_mode="r").shape[0] for p in "./fall_keypoints/"+ok.kp_file]
bad = ok[ok["T"] != ok.n_frames]
print(len(bad), "vidéos où T != n_frames")
print(bad[["id", "T", "n_frames"]].head())


def load_keypoints(path, width, height):
    a = np.load(path).astype(np.float32)   # (T, 33, 4)
    xy = a[..., :2] * [width, height]      # positions en pixels
    vis = a[..., 3]                        # visibilité
    return xy, vis

VIS_MIN = 0.5
SH, HP = [11, 12], [23, 24]

def torso_points(xy, vis):
    xy = xy.copy()
    xy[vis < VIS_MIN] = np.nan
    mid_sh = xy[:, SH].mean(axis=1)
    mid_hp = xy[:, HP].mean(axis=1)
    torso_len = np.linalg.norm(mid_sh - mid_hp, axis=1)
    return mid_sh, mid_hp, torso_len
def longest_gap(missing):
    best = cur = 0
    for m in missing:
        cur = cur + 1 if m else 0
        best = max(best, cur)
    return best
xy, vis = load_keypoints("fall_keypoints/keypoints/le2i_Coffee_room_01_video_14.npy", 320, 240)
mid_sh, mid_hp, L = torso_points(xy, vis)

print(mid_sh.shape, L.shape)
print("images avec tronc NaN :", np.isnan(L).sum(), "sur", len(L))
print("tronc médian (px) :", np.nanmedian(L))

ok = np.isfinite(L) & (L > 5)              # masque vrai/faux par image
md = pd.read_csv("./fall_keypoints/metadata.csv")

rows = []
for _, r in md[md.kp_file.notna()].iterrows():
    xy, vis = load_keypoints(f"./fall_keypoints/{r.kp_file}", r.width, r.height)
    _, _, L = torso_points(xy, vis)
    ok = np.isfinite(L) & (L > 5)
    d = dict(id=r.id, scene=r.scene, label=r.label, tout=ok.mean())
    if r.label == "fall" and r.fall_end > 0:
        s, e = int(r.fall_start), int(r.fall_end)
        d.update(avant=ok[:s].mean(), pendant=ok[s:e+1].mean(), apres=ok[e+1:].mean())
    rows.append(d)
df = pd.DataFrame(rows)
df.to_csv("torso_usability.csv", index=False)
chutes = df[df.label == "fall"].dropna(subset=["avant"])
for seg in ["avant", "pendant", "apres"]:
    print(seg, (chutes[seg] < 0.8).sum(), "sur", len(chutes))
print(chutes[chutes.pendant < 0.8].sort_values("pendant")[["id", "scene", "avant", "pendant", "apres"]])
pb = chutes[chutes.pendant < 0.8]
for _, r in md[md.id.isin(pb.id)].iterrows():
    xy, vis = load_keypoints(f"./fall_keypoints/{r.kp_file}", r.width, r.height)
    _, _, L = torso_points(xy, vis)
    ok = np.isfinite(L) & (L > 5)
    absent = np.isnan(xy).all(axis=(1, 2))
    s, e = int(r.fall_start), int(r.fall_end)
    print(r.id, "| absentes:", absent[s:e+1].sum(),
          "| inutilisables:", (~ok[s:e+1]).sum(), "| sur", e + 1 - s ,"| plus long trou:", longest_gap(~ok[s:e+1]))
