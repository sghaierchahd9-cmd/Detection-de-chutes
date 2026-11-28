"""Filtre de fausses alertes de chute.

- Validation croisee stratifiee (5 plis, melanges) avec predict_proba
- Comparaison de 3 modeles : RandomForest equilibre, RandomForest simple, HistGradientBoosting
- Choix automatique du seuil : on maximise la precision sous une contrainte de rappel minimal
- Sauvegarde du meilleur modele + de son seuil dans filtre.joblib

Colonnes attendues dans le CSV :
confiance, duree_sol_s, vitesse_descente, mouvement_apres_chute, heure, label

label : 1 = vraie chute, 0 = fausse alerte.

Usage : python model_training.py [chemin_du_csv]
"""
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (average_precision_score, classification_report,
                            confusion_matrix, f1_score, precision_recall_curve,
                            precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

# ----------------------------------------------------------------------------
# Parametres
# ----------------------------------------------------------------------------
CSV_PATH = r"Detection-de-chutes\machine-learning\evenements025.csv"
if len(sys.argv) > 1:
    CSV_PATH = sys.argv[1]

FEATURES_BRUTES = ["confiance", "duree_sol_s", "vitesse_descente",
                "mouvement_apres_chute", "heure"]
TARGET = "label"
N_SPLITS = 5
SEED = 42

RAPPEL_MIN = 0.95          # on ne veut presque jamais rejeter une vraie chute
HEURE_CYCLIQUE = True      # remplace `heure` par sin/cos (23h et 0h deviennent voisins)
GROUP_COL = None           # ex. "id_video" si plusieurs evenements viennent de la meme source
                        # -> active StratifiedGroupKFold pour eviter la fuite de donnees

# ----------------------------------------------------------------------------
# Donnees
# ----------------------------------------------------------------------------
df = pd.read_csv(CSV_PATH)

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
    if GROUP_COL:
        return StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED).split(X, y, groupes)
    return StratifiedKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED).split(X, y)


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

# ----------------------------------------------------------------------------
# Modele final entraine sur toutes les donnees
# ----------------------------------------------------------------------------
model = modeles()[meilleur_nom]()
model.fit(X, y)

if hasattr(model, "feature_importances_"):
    importances = pd.Series(model.feature_importances_, index=FEATURES).sort_values(ascending=False)
    print("=== feature_importances_ ===")
    print(importances.round(3).to_string())

joblib.dump({
    "model": model,
    "seuil": seuil_final,
    "features": FEATURES,
    "heure_cyclique": HEURE_CYCLIQUE,
    "nom": meilleur_nom,
}, "filtre.joblib")
print("\nModele + seuil sauvegardes dans filtre.joblib")

# Utilisation plus tard :
#   import joblib, numpy as np
#   bundle = joblib.load("filtre.joblib")
#   model, seuil = bundle["model"], bundle["seuil"]
#   # si bundle["heure_cyclique"] : ajouter heure_sin / heure_cos au DataFrame comme ci-dessus
#   p = model.predict_proba(X_nouveau[bundle["features"]])[:, list(model.classes_).index(1)]
#   est_vraie_chute = p >= seuil