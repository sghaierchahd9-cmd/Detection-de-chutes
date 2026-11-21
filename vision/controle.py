"""
S0 - Contrôle des keypoints (Vision / P1 partie A)

Usage (depuis le dossier du projet, venv activé) :
    python s0_control.py --meta metadata.csv --kp-dir keypoints --out s0_out --threshold 0.5

Entrées  : metadata.csv (avec colonne kp_file) + fichiers .npy de forme (T, 33, 4)
Sorties  : s0_out/s0_report.csv      un ligne par vidéo avec toutes les mesures
           s0_out/metadata_s0.csv    metadata + colonnes de contrôle + usable
           s0_out/skeleton_*.png     squelettes à regarder
           s0_out/validity_*.png     histogramme et frises de validité
Le metadata.csv d'origine n'est jamais modifié.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Connexions MediaPipe Pose (33 points), pour dessiner le squelette
POSE_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8), (9, 10),
    (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32), (27, 31), (28, 32),
]


def build_index(kp_dir):
    """basename -> chemin complet, pour retrouver un .npy où qu'il soit."""
    idx = {}
    for root, _, files in os.walk(kp_dir):
        for f in files:
            if f.endswith(".npy"):
                idx.setdefault(f, os.path.join(root, f))
    return idx


def resolve(kp_file, kp_dir, index):
    if not isinstance(kp_file, str):
        return None
    for cand in (kp_file, os.path.join(kp_dir, kp_file)):
        if os.path.isfile(cand):
            return cand
    return index.get(os.path.basename(kp_file))


def longest_run(mask):
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def analyse(path, row):
    kp = np.load(path)
    out = {"kp_path": path, "shape": str(kp.shape), "dtype": str(kp.dtype)}
    if kp.ndim != 3 or kp.shape[1] != 33:
        out.update(shape_ok=False)
        return out, None
    T = kp.shape[0]
    xy = kp[:, :, :2]
    nan_any = np.isnan(xy).any(axis=(1, 2))
    nan_all = np.isnan(xy).all(axis=(1, 2))
    valid = ~nan_any
    partial = nan_any & ~nan_all
    idx = np.flatnonzero(valid)

    out.update(
        shape_ok=True,
        T=T,
        n_frames_meta=row.get("n_frames"),
        T_matches=(int(row["n_frames"]) == T) if pd.notna(row.get("n_frames")) else None,
        n_valid=int(valid.sum()),
        valid_ratio=round(float(valid.mean()), 3),
        n_partial=int(partial.sum()),
        first_valid=int(idx[0]) if len(idx) else None,
        last_valid=int(idx[-1]) if len(idx) else None,
        longest_gap_inner=(
            longest_run(~valid[idx[0]: idx[-1] + 1]) if len(idx) else None
        ),
        valid_ratio_inner=(
            round(float(valid[idx[0]: idx[-1] + 1].mean()), 3) if len(idx) else None
        ),
        n_exact_zero_frames=int((np.nan_to_num(xy, nan=1.0) == 0).all(axis=(1, 2)).sum()),
    )
    if valid.any():
        v = kp[valid]
        out.update(
            x_min=float(v[..., 0].min()), x_max=float(v[..., 0].max()),
            y_min=float(v[..., 1].min()), y_max=float(v[..., 1].max()),
            vis_min=float(np.nanmin(v[..., 3])), vis_max=float(np.nanmax(v[..., 3])),
            out_of_frame_ratio=round(float(
                ((v[..., 0] < 0) | (v[..., 0] > 1) | (v[..., 1] < 0) | (v[..., 1] > 1)).mean()
            ), 4),
        )
    # validité à l'intérieur de l'intervalle de chute
    fs, fe = row.get("fall_start"), row.get("fall_end")
    if row.get("label") == "fall" and pd.notna(fs) and pd.notna(fe) and int(fe) > int(fs):
        seg = valid[int(fs): int(fe) + 1]
        out["valid_ratio_fall"] = round(float(seg.mean()), 3) if len(seg) else None
    return out, valid


def draw_skeleton(ax, pts, title):
    x, y = pts[:, 0], pts[:, 1]
    for a, b in POSE_CONNECTIONS:
        ax.plot([x[a], x[b]], [y[a], y[b]], "-", lw=1.2, color="tab:blue")
    ax.scatter(x, y, s=12, color="tab:red", zorder=3)
    for i in (0, 11, 12, 23, 24, 25, 26, 27, 28):
        ax.text(x[i], y[i], str(i), fontsize=7)
    ax.invert_yaxis()  # l'axe y de l'image pointe vers le bas
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", default="./fall_keypoints/metadata.csv")
    ap.add_argument("--kp-dir", default="./fall_keypoints/keypoints")
    ap.add_argument("--out", default="./fall_keypoints/s0_out")
    ap.add_argument("--threshold", type=float, default=0.5,
                    help="valid_ratio minimal pour usable=True")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    meta = pd.read_csv(args.meta)
    index = build_index(args.kp_dir)
    print(f"{len(meta)} vidéos dans metadata, {len(index)} .npy trouvés dans {args.kp_dir}")

    rows, valids = [], {}
    for _, r in meta.iterrows():
        row = r.to_dict()
        base = {"id": row.get("id"), "dataset": row.get("dataset"),
                "scene": row.get("scene"), "label": row.get("label"),
                "fps": row.get("fps"), "pose_ratio_meta": row.get("pose_ratio")}
        path = resolve(row.get("kp_file"), args.kp_dir, index)
        if path is None:
            base["status"] = "FICHIER_INTROUVABLE"
            rows.append(base)
            continue
        info, valid = analyse(path, row)
        base.update(info)
        base["status"] = "ok" if info.get("shape_ok") else "SHAPE_INATTENDUE"
        rows.append(base)
        if valid is not None:
            valids[row.get("id")] = (valid, row)

    rep = pd.DataFrame(rows)
    rep["usable"] = (rep["status"] == "ok") & (rep["valid_ratio"].fillna(0) >= args.threshold)
    if "pose_ratio_meta" in rep and "valid_ratio" in rep:
        rep["diff_vs_pose_ratio"] = (rep["valid_ratio"] - rep["pose_ratio_meta"]).round(3)
    rep.to_csv(os.path.join(args.out, "s0_report.csv"), index=False)

    # ---------------- Résumé console ----------------
    print("\n=== 1. Statuts ===")
    print(rep["status"].value_counts().to_string())
    ok = rep[rep["status"] == "ok"]
    miss = rep[rep["status"] == "FICHIER_INTROUVABLE"]
    if len(miss):
        print("\nFichiers introuvables par dataset / scène / label :")
        print(miss.groupby(["dataset", "scene", "label"]).size().to_string())

    print("\n=== 2. Forme et valeurs ===")
    print(f"T (nb d'images) : min {ok['T'].min()}, médiane {int(ok['T'].median())}, "
          f"max {ok['T'].max()} ; formes (33, 4) partout : "
          f"{bool(ok['shape'].str.endswith('33, 4)').all())}")
    if len(ok):
        print(f"x : [{ok.x_min.min():.3f}, {ok.x_max.max():.3f}]   "
              f"y : [{ok.y_min.min():.3f}, {ok.y_max.max():.3f}]   "
              f"visibilité : [{ok.vis_min.min():.3f}, {ok.vis_max.max():.3f}]")
        if max(ok.x_max.max(), ok.y_max.max()) > 5:
            print("-> coordonnées en PIXELS (valeurs de l'ordre de centaines)")
        else:
            print("-> coordonnées NORMALISÉES (0-1) ; les valeurs hors [0,1] sont des "
                  "points estimés hors du cadre")
            print(f"   points hors cadre : {ok.out_of_frame_ratio.mean():.2%} en moyenne, "
                  f"max {ok.out_of_frame_ratio.max():.2%} sur une vidéo")

    print("\n=== 3. T == n_frames de metadata ? ===")
    bad = ok[ok["T_matches"] == False]  # noqa: E712
    print(f"{len(bad)} incohérences sur {len(ok)}")
    if len(bad):
        print(bad[["id", "T", "n_frames_meta"]].head(15).to_string(index=False))

    print("\n=== 4. Qualité des détections (par dataset / scène) ===")
    print(ok.groupby(["dataset", "scene"])["valid_ratio"]
            .agg(["count", "mean", "min", "max"]).round(3).to_string())

    print("\n=== 5. Cohérence avec pose_ratio de metadata ===")
    d = ok["diff_vs_pose_ratio"].abs()
    print(f"écart absolu moyen {d.mean():.3f}, max {d.max():.3f}  "
          f"({(d > 0.05).sum()} vidéos avec écart > 0.05)")

    print("\n=== 6. Débuts de vidéo vides (personne absente au départ) ===")
    late = ok[ok["first_valid"].fillna(0) > 10]
    print(late.groupby("dataset").size().to_string() if len(late) else "aucune")

    print("\n=== 7. Chutes : détection pendant l'intervalle de chute ===")
    falls = meta.merge(rep[["id", "status"]], on="id")
    falls = falls[(falls.label == "fall") & (falls.status == "ok")]
    has_iv = falls.fall_start.notna() & falls.fall_end.notna()
    print("vidéos de chute extraites, avec / sans intervalle fall_start-fall_end :")
    print(pd.crosstab(falls.dataset, has_iv).to_string())
    if "valid_ratio_fall" in ok:
        f = ok.dropna(subset=["valid_ratio_fall"])
        print(f"{len(f)} vidéos avec intervalle, valid_ratio_fall moyen "
              f"{f.valid_ratio_fall.mean():.3f}, {(f.valid_ratio_fall < 0.5).sum()} sous 0.5")
        print(f.sort_values("valid_ratio_fall")[["id", "scene", "valid_ratio_fall"]]
              .head(10).to_string(index=False))

    print(f"\n=== 8. Seuil d'exclusion = {args.threshold} ===")
    print(f"usable=True : {int(rep.usable.sum())} / {len(ok)} vidéos extraites "
          f"({len(miss)} non extraites, hors total)")
    print(ok.groupby("dataset")["usable"].agg(["sum", "count"]).to_string())
    print("Vidéos exclues (valid_ratio < seuil) :")
    print(ok[~ok.usable].sort_values("valid_ratio")
            [["id", "scene", "valid_ratio", "valid_ratio_inner"]].to_string(index=False))
    print("Sensibilité au seuil :")
    for th in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        print(f"  {th:.1f} -> {int((ok.valid_ratio >= th).sum())} gardées avec valid_ratio, "
              f"{int((ok.valid_ratio_inner >= th).sum())} avec valid_ratio_inner")

    # ---------------- Métadonnées enrichies ----------------
    cols = ["id", "valid_ratio", "valid_ratio_inner", "first_valid", "last_valid", "longest_gap_inner",
            "valid_ratio_fall", "usable"]
    meta2 = meta.merge(rep[[c for c in cols if c in rep.columns]], on="id", how="left")
    meta2.to_csv(os.path.join(args.out, "metadata_s0.csv"), index=False)

    # ---------------- Figures ----------------
    fig, ax = plt.subplots(figsize=(7, 3.5))
    for ds, g in ok.groupby("dataset"):
        ax.hist(g.valid_ratio.dropna(), bins=20, range=(0, 1), alpha=0.6, label=ds)
    ax.axvline(args.threshold, color="k", ls="--", label=f"seuil {args.threshold}")
    ax.set_xlabel("valid_ratio"); ax.set_ylabel("nb de vidéos"); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "validity_hist.png"), dpi=130)
    plt.close(fig)

    # 2 vidéos pour le contrôle visuel : la meilleure et la plus faible (> 0)
    cand = ok[ok.valid_ratio > 0].sort_values("valid_ratio")
    picks = []
    if len(cand):
        picks = [cand.iloc[-1]["id"], cand.iloc[0]["id"]]
        # une vidéo proche de 0.27 si elle existe
        near = cand.iloc[(cand.valid_ratio - 0.27).abs().argsort()[:1]]
        if len(near) and near.iloc[0]["id"] not in picks:
            picks.append(near.iloc[0]["id"])

    for vid in picks:
        valid, row = valids[vid]
        path = rep.loc[rep.id == vid, "kp_path"].iloc[0]
        kp = np.load(path)
        vi = np.flatnonzero(valid)
        frames = [vi[0], vi[len(vi) // 2], vi[-1]]
        fig, axes = plt.subplots(1, 4, figsize=(15, 4),
                                 gridspec_kw={"width_ratios": [1, 1, 1, 2]})
        for a, t in zip(axes[:3], frames):
            draw_skeleton(a, kp[t, :, :2], f"{vid}\nimage {t}")
        axes[3].imshow(valid[None, :], aspect="auto", cmap="Greens", vmin=0, vmax=1)
        axes[3].set_yticks([]); axes[3].set_xlabel("image (vert = pose détectée)")
        fs, fe = row.get("fall_start"), row.get("fall_end")
        if pd.notna(fs) and pd.notna(fe) and int(fe) > int(fs):
            axes[3].axvspan(int(fs), int(fe), color="red", alpha=0.25)
        axes[3].set_title(f"valid_ratio = {valid.mean():.2f}", fontsize=9)
        fig.tight_layout()
        safe = str(vid).replace("/", "_").replace("\\", "_")
        fig.savefig(os.path.join(args.out, f"skeleton_{safe}.png"), dpi=130)
        plt.close(fig)

    print(f"\nFichiers écrits dans {args.out}/ : s0_report.csv, metadata_s0.csv, "
          f"validity_hist.png, {len(picks)} skeleton_*.png")


if __name__ == "__main__":
    sys.exit(main())