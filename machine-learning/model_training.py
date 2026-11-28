"""Filtre de fausses alertes de chute.

- Validation croisee stratifiee par video (5 plis) avec predict_proba
- Comparaison de 3 modeles : RandomForest equilibre, RandomForest simple, HistGradientBoosting
- Choix automatique du seuil : on maximise la precision sous une contrainte de rappel minimal
- Sauvegarde du meilleur modele + de son seuil dans filtre.joblib

Colonnes attendues dans le CSV :
video, confiance, vitesse_descente, label

label : 1 = vraie chute, 0 = fausse alerte.

Usage : python model_training.py [chemin_du_csv]

Le CSV doit contenir une colonne de groupe (video/video_id/id_video) afin que
les événements d'une même vidéo ne soient jamais répartis entre train et test.
Le CSV synthétique livré avec le dépôt ne peut pas produire un modèle final.
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (average_precision_score, classification_report,
                            confusion_matrix, f1_score, precision_recall_curve,
                            precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold

# ----------------------------------------------------------------------------
# Parametres
# ----------------------------------------------------------------------------
CSV_PATH = Path(__file__).resolve().with_name("evenements025.csv")
if len(sys.argv) > 1:
    CSV_PATH = Path(sys.argv[1]).expanduser().resolve()

FEATURES_BRUTES = ["confiance", "vitesse_descente"]
TARGET = "label"
N_SPLITS = 5
SEED = 42

RAPPEL_MIN = 0.95          # on ne veut presque jamais rejeter une vraie chute
HEURE_CYCLIQUE = False     # l'heure réelle n'est pas disponible dans les événements exportés
GROUP_CANDIDATES = ("video", "video_id", "id_video")

# ----------------------------------------------------------------------------
# Donnees
# ----------------------------------------------------------------------------
df = pd.read_csv(CSV_PATH)

GROUP_COL = next((name for name in GROUP_CANDIDATES if name in df.columns), None)
if GROUP_COL is None:
    sys.exit(
        "Entraînement annulé : le CSV doit contenir une colonne vidéo "
        f"({', '.join(GROUP_CANDIDATES)}). Le jeu fourni ({CSV_PATH.name}) est "
        "synthétique et sans groupes; ses scores ne seraient pas une validation fiable."
    )

colonnes_requises = FEATURES_BRUTES + [TARGET] + ([GROUP_COL] if GROUP_COL else [])
manquantes = [c for c in colonnes_requises if c not in df.columns]
if manquantes:
    sys.exit(f"Colonnes manquantes dans le CSV : {manquantes}")

if HEURE_CYCLIQUE:
    df["heure_sin"] = np.sin(2 * np.pi * df["heure"] / 24)
    df["heure_cos"] = np.cos(2 * np.pi * df["heure"] / 24)
    FEATURES = [c for c in FEATURES_BRUTES if c != "heure"] + ["heure_sin", "heure_cos"]
else:
    FEATURES = list(FEATURES_BRUTES)

X = df[FEATURES]
y = df[TARGET]
groupes = df[GROUP_COL] if GROUP_COL else None
if not set(y.unique()).issubset({0, 1}) or set(y.unique()) != {0, 1}:
    sys.exit("Le label doit contenir les deux classes 0 (fausse alerte) et 1 (vraie chute).")
if groupes.isna().any():
    sys.exit(f"La colonne de groupes {GROUP_COL!r} contient des valeurs vides.")
groupes_par_classe = df.assign(_groupe=groupes).groupby(TARGET)["_groupe"].nunique()
if len(groupes_par_classe) < 2 or int(groupes_par_classe.min()) < N_SPLITS:
    sys.exit(
        f"Entraînement annulé : chaque classe doit apparaître dans au moins "
        f"{N_SPLITS} vidéos distinctes pour la validation groupée."
    )

print(f"{len(df)} lignes | vraies chutes : {int(y.sum())} | fausses alertes : {int((y == 0).sum())}")
print(f"Variables : {FEATURES}\n")


# ----------------------------------------------------------------------------
# Modeles
# ----------------------------------------------------------------------------
def modeles():
    return {
        "RF equilibre": lambda: RandomForestClassifier(
            n_estimators=300, class_weight="balanced", min_samples_leaf=3,
            random_state=SEED, n_jobs=-1),
        "RF simple": lambda: RandomForestClassifier(
            n_estimators=300, min_samples_leaf=3,
            random_state=SEED, n_jobs=-1),
        "HistGradientBoosting": lambda: HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=300, max_depth=6,
            min_samples_leaf=20, l2_regularization=1.0,
            early_stopping=True, validation_fraction=0.1, n_iter_no_change=20,
            random_state=SEED),
    }


def proba_chute(modele, X_):
    """Probabilite de la classe 1 (vraie chute), quel que soit l'ordre des classes."""
    col = list(modele.classes_).index(1)
    return modele.predict_proba(X_)[:, col]


def decoupage():
    return StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED).split(X, y, groupes)


def probas_hors_entrainement(fabrique):
    """Probabilites 'vraie chute' predites sur chaque pli de test (jamais vues a l'entrainement)."""
    p = np.zeros(len(df), dtype=float)
    for idx_train, idx_test in decoupage():
        m = fabrique()
        m.fit(X.iloc[idx_train], y.iloc[idx_train])
        p[idx_test] = proba_chute(m, X.iloc[idx_test])
    return p


# ----------------------------------------------------------------------------
# Choix du seuil
# ----------------------------------------------------------------------------
def choisir_seuil(y_true, p, rappel_min):
    """Seuil qui maximise la precision tout en gardant rappel >= rappel_min.

    Si le rappel minimal est inatteignable, on retombe sur le seuil le plus bas.
    """
    prec, rap, seuils = precision_recall_curve(y_true, p)
    prec, rap = prec[:-1], rap[:-1]          # alignes sur `seuils`
    ok = np.flatnonzero(rap >= rappel_min)
    if len(ok) == 0:
        return float(seuils[0]), False
    precision_max = prec[ok].max()
    meilleurs = ok[prec[ok] >= precision_max - 1e-12]
    return float(seuils[meilleurs[-1]]), True   # en cas d'egalite, le seuil le plus haut


def seuil_f1_max(y_true, p):
    prec, rap, seuils = precision_recall_curve(y_true, p)
    f1 = 2 * prec[:-1] * rap[:-1] / np.clip(prec[:-1] + rap[:-1], 1e-12, None)
    return float(seuils[int(np.argmax(f1))])


def metriques(y_true, p, seuil):
    pred = (p >= seuil).astype(int)
    return {
        "seuil": seuil,
        "precision": precision_score(y_true, pred, zero_division=0),
        "rappel": recall_score(y_true, pred, zero_division=0),
        "f1": f1_score(y_true, pred, zero_division=0),
        "faux_rejets": int(((pred == 0) & (y_true == 1)).sum()),    # vraies chutes perdues
        "fausses_alertes_gardees": int(((pred == 1) & (y_true == 0)).sum()),
    }


def metriques_videos(df_events, p, seuil):
    """Mesure la détection des vidéos de chute et les normales alertées, par vidéo."""
    scored = df_events[[GROUP_COL, "video_type", TARGET]].copy()
    scored["pred"] = (p >= seuil).astype(int)
    chutes = videos_normales_alertees = 0
    chutes_detectees = 0
    normales = 0
    for _, groupe in scored.groupby(GROUP_COL):
        if (groupe["video_type"] == "normale").all():
            normales += 1
            videos_normales_alertees += int(groupe["pred"].any())
        elif (groupe[TARGET] == 1).any():
            chutes += 1
            chutes_detectees += int(((groupe[TARGET] == 1) & (groupe["pred"] == 1)).any())
    return {
        "chutes_videos_detectees": chutes_detectees,
        "chutes_videos_total": chutes,
        "videos_normales_avec_alerte": videos_normales_alertees,
        "videos_normales_total": normales,
    }


# ----------------------------------------------------------------------------
# Comparaison des modeles
# ----------------------------------------------------------------------------
resultats = {}
for nom, fabrique in modeles().items():
    p = probas_hors_entrainement(fabrique)
    seuil, atteint = choisir_seuil(y, p, RAPPEL_MIN)
    resultats[nom] = {
        "proba": p,
        "pr_auc": average_precision_score(y, p),
        "roc_auc": roc_auc_score(y, p),
        "seuil_rappel": seuil,
        "rappel_atteint": atteint,
        "m_rappel": metriques(y, p, seuil),
        "m_f1": metriques(y, p, seuil_f1_max(y, p)),
    }

print(f"=== Comparaison (validation croisee, objectif : rappel >= {RAPPEL_MIN:.0%}) ===")
tableau = pd.DataFrame({
    nom: {
        "PR-AUC": r["pr_auc"],
        "ROC-AUC": r["roc_auc"],
        "seuil (rappel cible)": r["seuil_rappel"],
        "precision": r["m_rappel"]["precision"],
        "rappel": r["m_rappel"]["rappel"],
        "F1": r["m_rappel"]["f1"],
        "chutes perdues": r["m_rappel"]["faux_rejets"],
        "fausses alertes gardees": r["m_rappel"]["fausses_alertes_gardees"],
    }
    for nom, r in resultats.items()
}).T
print(tableau.round(3).to_string())

print("\n=== Pour info : seuil qui maximise le F1 ===")
tableau_f1 = pd.DataFrame({
    nom: {k: r["m_f1"][k] for k in ("seuil", "precision", "rappel", "f1")}
    for nom, r in resultats.items()
}).T
print(tableau_f1.round(3).to_string())

# ----------------------------------------------------------------------------
# Meilleur modele (PR-AUC : independante du seuil)
# ----------------------------------------------------------------------------
meilleur_nom = max(resultats, key=lambda n: resultats[n]["pr_auc"])
meilleur = resultats[meilleur_nom]
seuil_final = meilleur["seuil_rappel"]
p_best = meilleur["proba"]
pred_best = (p_best >= seuil_final).astype(int)

print(f"\n>>> Meilleur modele : {meilleur_nom} (PR-AUC = {meilleur['pr_auc']:.3f})")
if not meilleur["rappel_atteint"]:
    print(f"    ATTENTION : rappel {RAPPEL_MIN:.0%} inatteignable, seuil le plus bas utilise.")
print(f">>> Seuil retenu : {seuil_final:.3f}")

print(f"\nMatrice de confusion (lignes = reel, colonnes = predit) :")
print(confusion_matrix(y, pred_best))
print("\n" + classification_report(
    y, pred_best, target_names=["fausse alerte", "vraie chute"], zero_division=0))
print("Note : le seuil est choisi sur les memes predictions hors-entrainement que celles evaluees,")
print("       l'estimation est donc legerement optimiste.\n")
video_metrics = metriques_videos(df, p_best, seuil_final)
print("Métriques par vidéo :")
print(video_metrics)

# ----------------------------------------------------------------------------
# Modele final entraine sur toutes les donnees
# ----------------------------------------------------------------------------
model = modeles()[meilleur_nom]()
model.fit(X, y)

if hasattr(model, "feature_importances_"):
    importances = pd.Series(model.feature_importances_, index=FEATURES).sort_values(ascending=False)
    print("=== feature_importances_ ===")
    print(importances.round(3).to_string())

rapport = {
    "csv": str(CSV_PATH),
    "evenements": int(len(df)),
    "videos": int(df[GROUP_COL].nunique()),
    "group_column": GROUP_COL,
    "folds": N_SPLITS,
    "objectif_rappel": RAPPEL_MIN,
    "modele": meilleur_nom,
    "seuil": seuil_final,
    "metriques_evenements": metriques(y, p_best, seuil_final),
    "metriques_videos": video_metrics,
}
rapport_path = Path(__file__).resolve().with_name("filtre_rapport.json")
rapport_path.write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")

joblib.dump({
    "model": model,
    "seuil": seuil_final,
    "features": FEATURES,
    "heure_cyclique": HEURE_CYCLIQUE,
    "nom": meilleur_nom,
    "validation": rapport,
}, Path(__file__).resolve().with_name("filtre.joblib"))
print(f"\nModele + seuil sauvegardes dans {Path(__file__).resolve().with_name('filtre.joblib')}")

# Utilisation plus tard :
#   import joblib, numpy as np
#   bundle = joblib.load("filtre.joblib")
#   model, seuil = bundle["model"], bundle["seuil"]
#   # si bundle["heure_cyclique"] : ajouter heure_sin / heure_cos au DataFrame comme ci-dessus
#   p = model.predict_proba(X_nouveau[bundle["features"]])[:, list(model.classes_).index(1)]
#   est_vraie_chute = p >= seuil
