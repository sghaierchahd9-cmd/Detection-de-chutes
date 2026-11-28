"""Entraînement de l'Isolation Forest sur le trafic normal (tâche 6).

Principe : le modèle apprend UNIQUEMENT à partir de fenêtres étiquetées
"normal". Il n'a jamais vu d'attaque pendant l'entraînement ; il apprend la
forme du trafic normal et juge ensuite tout ce qui s'en écarte. On vérifie
sa qualité avec deux jeux qu'il n'a pas appris : un jeu normal séparé (pour
les faux positifs) et les fenêtres d'attaque (pour la détection).

Entrées :
  --normal   CSV de variables (sortie d'extraire_variables.py), fenêtres
             normales qui serviront à l'entraînement ET au test (split
             automatique).
  --attaques CSV de variables, fenêtres contenant des attaques étiquetées,
             utilisé uniquement en test (jamais à l'entraînement).

Sortie :
  securite/modele/isolation_forest.joblib   le modèle entraîné
  securite/modele/seuil.txt                 le seuil de décision choisi
  Le rapport de détection et de faux positifs est affiché dans le terminal.
"""
import argparse
import os

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split

# Variables utilisées par le modèle. nb_connexions est exclue par défaut
# (NaN tant que P7 n'a pas fourni sa source) ; ajoutée automatiquement dès
# qu'elle est renseignée dans les CSV d'entrée.
VARIABLES_BASE = ["messages_par_s", "taille_moyenne", "nb_canaux", "regularite"]


def preparer(df, variables):
    """Nettoie un tableau de variables avant de le donner au modèle.

    - Écarte les fenêtres avec un seul message (regularite à NaN, car il n'y
      a rien à comparer) : elles sont trop peu informatives et fausseraient
      l'entraînement si on les mettait à 0 par défaut.
    - Ne garde que les colonnes de `variables`, dans l'ordre attendu par le
      modèle (scikit-learn ne se fie pas aux noms de colonnes).
    """
    df = df.dropna(subset=variables).copy()
    return df, df[variables].to_numpy()


def choisir_variables(df):
    """Ajoute nb_connexions aux variables si elle est renseignée quelque part.

    Tant que P7 n'a pas de source pour cette variable, la colonne est
    entièrement NaN dans tous tes CSV : on l'exclut alors automatiquement,
    plutôt que de planter ou de la remplir arbitrairement.
    """
    variables = list(VARIABLES_BASE)
    if "nb_connexions" in df.columns and df.nb_connexions.notna().any():
        variables.append("nb_connexions")
    return variables


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--normal", required=True, help="CSV de variables, trafic normal")
    p.add_argument("--attaques", help="CSV de variables, fenêtres d'attaque (test only)")
    p.add_argument("--contamination", type=float, default=0.02,
                   help="proportion attendue d'anomalies dans le jeu normal "
                        "(sert à régler le seuil interne du modèle)")
    p.add_argument("--sortie-dir", default="modele")
    args = p.parse_args()

    normal = pd.read_csv(args.normal)
    variables = choisir_variables(normal)
    print("Variables utilisées :", variables)
    if "nb_connexions" not in variables:
        print("  (nb_connexions exclue : colonne vide, en attente de la source "
              "de P7)")

    normal, X_normal = preparer(normal, variables)

    # Entraînement/test SÉPARÉS PAR FICHIER quand c'est possible serait plus
    # rigoureux (éviter de couper une même séquence en deux), mais un simple
    # split aléatoire suffit ici : les fenêtres sont déjà des résumés
    # indépendants les unes des autres, pas des images d'une vidéo continue.
    X_train, X_test_normal = train_test_split(X_normal, test_size=0.3, random_state=42)

    modele = IsolationForest(
        n_estimators=200,
        contamination=args.contamination,
        random_state=42,
    )
    modele.fit(X_train)

    # --- Évaluation sur le jeu normal de test : mesure des faux positifs ---
    pred_normal = modele.predict(X_test_normal)  # 1 = normal, -1 = anomalie
    faux_positifs = (pred_normal == -1).sum()
    print(f"\nJeu normal de test : {len(X_test_normal)} fenêtres, "
          f"{faux_positifs} faux positifs "
          f"({100 * faux_positifs / len(X_test_normal):.1f} %)")

    # --- Évaluation sur les attaques : mesure de la détection -------------
    if args.attaques:
        attaques = pd.read_csv(args.attaques)
        attaques = attaques[attaques.label != "normal"]
        attaques, X_attaques = preparer(attaques, variables)
        if len(X_attaques) == 0:
            print("\nAucune fenêtre d'attaque exploitable dans", args.attaques)
        else:
            pred_attaques = modele.predict(X_attaques)
            attaques = attaques.assign(predit_anomalie=(pred_attaques == -1))
            print(f"\nFenêtres d'attaque : {len(attaques)} au total")
            print(attaques.groupby("label").predit_anomalie
                 .agg(["sum", "count"])
                 .rename(columns={"sum": "detectees", "count": "total"}))

    # --- Sauvegarde ---------------------------------------------------------
    os.makedirs(args.sortie_dir, exist_ok=True)
    chemin_modele = os.path.join(args.sortie_dir, "isolation_forest.joblib")
    joblib.dump({"modele": modele, "variables": variables}, chemin_modele)
    print(f"\nModèle sauvegardé dans {chemin_modele}")


if __name__ == "__main__":
    main()