"""Train and evaluate the P3 Isolation Forest with capture-level holdout."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import GroupShuffleSplit

VARIABLES_BASE = ["messages_par_s", "taille_moyenne", "nb_canaux", "regularite"]


def choisir_variables(df):
    variables = list(VARIABLES_BASE)
    if "nb_connexions" in df and df["nb_connexions"].notna().any():
        variables.append("nb_connexions")
    return variables


def preparer(df, variables):
    propre = df.dropna(subset=variables).copy()
    for variable in variables:
        propre[variable] = pd.to_numeric(propre[variable], errors="coerce")
    propre = propre.replace([np.inf, -np.inf], np.nan).dropna(subset=variables)
    return propre


def creer_modele(contamination, seed=42):
    return IsolationForest(
        n_estimators=300,
        contamination=contamination,
        random_state=seed,
        n_jobs=-1,
    )


def taux_anomalies(modele, df, variables):
    if df.empty:
        return {"fenetres": 0, "anomalies": 0, "taux": None}
    predictions = modele.predict(df[variables].to_numpy(dtype=float)) == -1
    return {
        "fenetres": int(len(df)),
        "anomalies": int(predictions.sum()),
        "taux": float(predictions.mean()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normal", required=True, help="variables de captures normales")
    parser.add_argument("--attaques", help="variables d'attaques, gardées pour l'évaluation")
    parser.add_argument("--contamination", type=float, default=0.02)
    parser.add_argument("--sortie-dir", default="modele")
    args = parser.parse_args()
    if not 0 < args.contamination <= 0.5:
        parser.error("--contamination doit être dans ]0, 0.5]")

    normal = pd.read_csv(args.normal)
    if "scenario" not in normal:
        parser.error(
            "Le CSV normal doit contenir 'scenario'. Régénérer les variables "
            "avec extraire_variables.py pour conserver le nom de chaque capture."
        )
    variables = choisir_variables(normal)
    normal = preparer(normal, variables)
    if "label" in normal:
        normal = normal[normal["label"] == "normal"]
    groupes = normal["scenario"].astype(str)
    if groupes.nunique() < 2:
        parser.error("Il faut au moins deux captures normales distinctes pour la validation.")
    if len(normal) < 20:
        parser.error("Pas assez de fenêtres normales exploitables (minimum 20).")

    # Aucun scénario, ni ses fenêtres voisines, ne se retrouve des deux côtés.
    split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    idx_train, idx_test = next(split.split(normal[variables], groups=groupes))
    train = normal.iloc[idx_train]
    validation = normal.iloc[idx_test]
    if train.empty or validation.empty:
        parser.error("Le découpage par capture produit un jeu vide; ajouter des captures.")

    modele_eval = creer_modele(args.contamination)
    modele_eval.fit(train[variables].to_numpy(dtype=float))
    normal_metrics = taux_anomalies(modele_eval, validation, variables)

    attaques_metrics = {"non_evaluables": {}}
    if args.attaques:
        attaques = pd.read_csv(args.attaques)
        if "label" in attaques:
            attaques = attaques[attaques["label"] != "normal"]
        labels_avant = attaques["label"].value_counts().to_dict() if "label" in attaques else {}
        attaques = preparer(attaques, variables)
        labels_apres = attaques["label"].value_counts().to_dict() if "label" in attaques else {}
        attaques_metrics["non_evaluables"] = {
            str(label): int(count - labels_apres.get(label, 0))
            for label, count in labels_avant.items()
            if count - labels_apres.get(label, 0) > 0
        }
        if not attaques.empty:
            predictions = modele_eval.predict(attaques[variables].to_numpy(dtype=float)) == -1
            attaques = attaques.assign(detectee=predictions)
            attaques_metrics["par_type"] = {
                str(label): {
                    "fenetres": int(len(groupe)),
                    "detectees": int(groupe["detectee"].sum()),
                    "taux_detection": float(groupe["detectee"].mean()),
                }
                for label, groupe in attaques.groupby("label")
            }

    # L'artefact de production utilise toutes les captures normales après
    # avoir mesuré les résultats sur le holdout indépendant.
    modele_final = creer_modele(args.contamination)
    modele_final.fit(normal[variables].to_numpy(dtype=float))
    rapport = {
        "algorithme": "IsolationForest",
        "variables": variables,
        "contamination": args.contamination,
        "validation": {
            "type": "capture_holdout",
            "captures_entrainement": sorted(train["scenario"].astype(str).unique().tolist()),
            "captures_validation": sorted(validation["scenario"].astype(str).unique().tolist()),
            "normal": normal_metrics,
            "attaques": attaques_metrics,
        },
        "fenetres_entrainement": int(len(normal)),
    }
    sortie = Path(args.sortie_dir)
    sortie.mkdir(parents=True, exist_ok=True)
    joblib.dump({"modele": modele_final, "variables": variables, "validation": rapport},
                sortie / "isolation_forest.joblib")
    (sortie / "rapport_validation.json").write_text(
        json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(rapport, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
