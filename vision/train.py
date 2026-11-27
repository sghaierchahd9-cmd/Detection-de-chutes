"""
train.py : entraînement du LSTM sur les vraies fenêtres (windows.npz), avec le MÊME protocole que la baseline.

  1. Leave-one-scene-out (4 folds) : on mesure la généralisation à une scène jamais vue.
  2. Modèle final : entraîné sur toutes les scènes, exporté pour l'agent.

Usage (depuis le dossier qui contient data_utils.py, features.py, windows.npz, splits/) :
    python train.py
    python train.py --missing-flag        # ajoute 7 masques de valeurs manquantes (F = 14)
"""
import argparse
import json
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import precision_recall_curve

from data_utils import (load_windows, load_splits, fold_indices, Standardizer,
                        class_weights, protocol_metrics)
from lstm_model import LSTMDetector

BASELINE_F1 = 0.79   # score à battre (LOSO, remis par la partie A)


def proba(model, X, bs=512):
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), bs):
            out.append(torch.sigmoid(model(torch.from_numpy(X[i:i + bs]))).numpy())
    return np.concatenate(out)


def fit(Xtr, ytr, Xva, yva, a):
    """Entraîne avec poids de classes + arrêt anticipé sur la perte de VALIDATION. Retourne le meilleur modèle."""
    torch.manual_seed(a.seed)
    model = LSTMDetector(Xtr.shape[-1], a.hidden)
    w = class_weights(ytr)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(w[1] / w[0], dtype=torch.float32))
    opt = torch.optim.Adam(model.parameters(), lr=a.lr)
    Xt, yt = torch.from_numpy(Xtr), torch.from_numpy(ytr.astype("float32"))
    Xv, yv = torch.from_numpy(Xva), torch.from_numpy(yva.astype("float32"))

    best, best_state, wait = float("inf"), None, 0
    for epoch in range(a.epochs):
        model.train()
        perm = torch.randperm(len(Xt))
        for i in range(0, len(Xt), a.batch):
            idx = perm[i:i + a.batch]
            opt.zero_grad()
            loss_fn(model(Xt[idx]), yt[idx]).backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            val = loss_fn(model(Xv), yv).item()
        if val < best:
            best, wait = val, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            wait += 1
            if wait >= a.patience:
                break
    model.load_state_dict(best_state)
    return model, best, epoch + 1


def choose_threshold(yva, pva):
    """Seuil qui maximise le F1 par fenêtre sur la VALIDATION (jamais sur le test)."""
    if yva.sum() == 0:
        return 0.5
    prec, rec, thr = precision_recall_curve(yva, pva)
    f1 = 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-12)
    return float(thr[int(np.argmax(f1))])


def show(tag, r):
    print(f"{tag:<16} P={r['P']:.2f} R={r['R']:.2f} F1={r['F1']:.2f} | "
          f"chutes {r['chutes_detectees']}/{r['chutes']} | "
          f"normales avec alerte {r['normales_avec_alerte']}/{r['normales']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="windows.npz")
    ap.add_argument("--splits", default="splits/split_scenes.json")
    ap.add_argument("--out", default="models")
    ap.add_argument("--hidden", type=int, default=32)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--missing-flag", action="store_true")
    ap.add_argument("--skip-final", action="store_true")
    a = ap.parse_args()

    data, split = load_windows(a.data), load_splits(a.splits)
    X, y, vid = data["X"], data["y"], data["vid"]

    # ---------- 1. Leave-one-scene-out ----------
    all_pred, all_y, all_vid = [], [], []
    for fold in split["folds"]:
        scene = fold["test_scene"]
        idx = fold_indices(data, split, scene)          # ambiguës déjà exclues
        std = Standardizer().fit(X[idx["train"]])       # stats du TRAIN seulement
        T = lambda k: std.transform(X[idx[k]], add_missing_flag=a.missing_flag)
        Xtr, Xva, Xte = T("train"), T("val"), T("test")
        ytr, yva, yte = y[idx["train"]], y[idx["val"]], y[idx["test"]]

        model, best, n_ep = fit(Xtr, ytr, Xva, yva, a)
        thr = choose_threshold(yva, proba(model, Xva))
        pred = proba(model, Xte) >= thr
        res = protocol_metrics(pred, yte, vid[idx["test"]])
        show(f"{scene} (t={thr:.2f})", res)
        all_pred.append(pred); all_y.append(yte); all_vid.append(vid[idx["test"]])

    glob = protocol_metrics(np.concatenate(all_pred), np.concatenate(all_y), np.concatenate(all_vid))
    print("-" * 80)
    show("GLOBAL LOSO", glob)
    print(f"baseline à battre : F1 {BASELINE_F1}, 82/96 chutes, 7/31 normales avec alerte")

    if a.skip_final:
        return

    # ---------- 2. Modèle final : toutes les scènes ----------
    # validation = union des vidéos de validation des 4 folds ; train = tout le reste (ambiguës exclues)
    val_vids = np.unique(np.concatenate([f["val_videos"] for f in split["folds"]]))
    keep = y >= 0
    itr = np.where(~np.isin(vid, val_vids) & keep)[0]
    iva = np.where(np.isin(vid, val_vids) & keep)[0]

    std = Standardizer().fit(X[itr])
    Xtr = std.transform(X[itr], add_missing_flag=a.missing_flag)
    Xva = std.transform(X[iva], add_missing_flag=a.missing_flag)
    model, best, n_ep = fit(Xtr, y[itr], Xva, y[iva], a)
    thr = choose_threshold(y[iva], proba(model, Xva))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), out / "lstm_vision.pt")
    std.save(out / "standardizer.json")
    (out / "lstm_vision.json").write_text(json.dumps({
        "F": int(Xtr.shape[-1]), "T": int(Xtr.shape[1]), "hidden": a.hidden,
        "threshold": thr, "add_missing_flag": a.missing_flag,
        "smooth_s": data["smooth_s"], "n_epochs": n_ep,
    }, indent=2), encoding="utf-8")
    print(f"modèle final exporté dans {out}/ (seuil {thr:.3f}, {n_ep} epochs)")


if __name__ == "__main__":
    main()