"""Extraction des variables par fenêtre de 10 s et par équipement (tâche 5).

Entrée : un ou plusieurs CSV produits par entrainement/enregistreur.py
         (colonnes t_reception, topic, source, taille_octets, qos, retained,
         etiquette), plus, si présent, donnees/attaques.csv (type, equipement,
         t_debut, t_fin, parametres) pour étiqueter automatiquement les
         fenêtres qui tombent pendant une attaque.

Sortie : un CSV "une ligne par équipement et par fenêtre de 10 s", avec les
         variables décrites par le guide : messages/s, taille moyenne,
         nombre de canaux, nombre de connexions, régularité - plus la
         colonne label utilisée pour l'entraînement et l'évaluation.

Usage :
    python entrainement\\extraire_variables.py donnees\\normal_3ch.csv ...
    python entrainement\\extraire_variables.py donnees\\*.csv --sortie donnees\\variables.csv
"""
import argparse
import glob
import os

import numpy as np
import pandas as pd

TAILLE_FENETRE_S = 10.0


def charger_messages(chemins):
    """Lit et concatène les CSV d'entrée, en écartant les messages retained.

    Les messages retained sont rejoués par le broker à la connexion : ils ne
    représentent pas un évènement réel survenu à cet instant, donc ils
    fausseraient le compte de messages d'une fenêtre s'ils y étaient inclus.
    """
    trames = []
    for motif in chemins:
        for chemin in sorted(glob.glob(motif)):
            df = pd.read_csv(chemin)
            # Garder l'identité de la capture pour séparer entraînement et
            # validation par scénario (les fenêtres voisines sont corrélées).
            df["scenario"] = os.path.splitext(os.path.basename(chemin))[0]
            trames.append(df)
    if not trames:
        raise SystemExit("Aucun fichier trouvé pour : " + ", ".join(chemins))
    messages = pd.concat(trames, ignore_index=True)
    return messages[messages.retained == 0].copy()


def charger_attaques(chemin="donnees/attaques.csv"):
    """Charge le journal des attaques simulées, si présent.

    Renvoie une liste de (equipement, type, t_debut, t_fin) utilisée pour
    étiqueter automatiquement les fenêtres : toute fenêtre dont le milieu
    tombe dans [t_debut, t_fin] pour cet équipement reçoit ce type en label.
    """
    if not os.path.exists(chemin):
        return []
    df = pd.read_csv(chemin)
    return list(df[["equipement", "type", "t_debut", "t_fin"]].itertuples(index=False))


def etiqueter(equipement, t_milieu, attaques):
    """Trouve le type d'attaque en cours pour cet équipement à cet instant.

    Renvoie "normal" si aucune attaque ne couvre ce moment pour cet
    équipement précis : un autre équipement peut être attaqué en même temps
    sans que celui-ci ne soit concerné.
    """
    for eq, type_, t_debut, t_fin in attaques:
        if eq == equipement and t_debut <= t_milieu <= t_fin:
            return type_
    return "normal"


def extraire(messages, attaques):
    """Calcule les variables par équipement et par fenêtre de 10 s.

    Étapes :
      1. Attribue à chaque message le numéro de sa fenêtre de 10 s, en
         repartant du tout premier message de tout le jeu de données (fenêtre
         0 = les 10 premières secondes observées, etc.), pour que les
         fenêtres soient alignées entre les différents fichiers rejoués.
      2. Regroupe par (source, fenêtre) et calcule les variables demandées.
      3. Ajoute le label (normal / type d'attaque) à partir du journal.
    """
    t0 = messages.t_reception.min()
    messages = messages.copy()
    messages["fenetre"] = ((messages.t_reception - t0) // TAILLE_FENETRE_S).astype(int)

    lignes = []
    cles = ["scenario", "source", "fenetre"] if "scenario" in messages else ["source", "fenetre"]
    for cle, groupe in messages.groupby(cles):
        if len(cles) == 3:
            scenario, source, fenetre = cle
        else:
            source, fenetre = cle
            scenario = "capture_unique"
        t_debut_fenetre = t0 + fenetre * TAILLE_FENETRE_S
        t_milieu = t_debut_fenetre + TAILLE_FENETRE_S / 2

        # Régularité : écart-type des intervalles entre messages consécutifs
        # de cet équipement dans cette fenêtre. Petit = rythme régulier
        # (normal) ; grand, ou 0 avec un seul message = rien à comparer.
        instants = groupe.t_reception.sort_values().to_numpy()
        intervalles = np.diff(instants)
        regularite = float(np.std(intervalles)) if len(intervalles) >= 1 else np.nan
        lignes.append({
            "scenario": scenario,
            "source": source,
            "fenetre": fenetre,
            "t_debut_fenetre": round(t_debut_fenetre, 3),
            "messages_par_s": len(groupe) / TAILLE_FENETRE_S,
            "taille_moyenne": groupe.taille_octets.mean(),
            "nb_canaux": groupe.topic.nunique(),
            # Nombre de connexions : pas observable depuis les messages
            # publiés seuls (voir limite plus bas). Colonne gardée à NaN en
            # attendant la source de P7 ($SYS ciblé ou compteur par CN).
            "nb_connexions": np.nan,
            "regularite": regularite,
            "label": etiqueter(source, t_milieu, attaques),
        })
    return pd.DataFrame(lignes).sort_values(["source", "fenetre"]).reset_index(drop=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("fichiers", nargs="+", help="CSV d'entrée (motifs glob acceptés)")
    p.add_argument("--sortie", default="donnees/variables.csv")
    p.add_argument("--attaques", default="donnees/attaques.csv")
    args = p.parse_args()

    messages = charger_messages(args.fichiers)
    attaques = charger_attaques(args.attaques)
    variables = extraire(messages, attaques)

    os.makedirs(os.path.dirname(args.sortie) or ".", exist_ok=True)
    variables.to_csv(args.sortie, index=False)

    print(f"{len(variables)} lignes (équipement x fenêtre) écrites dans {args.sortie}")
    print("Répartition des labels :")
    print(variables.label.value_counts())
    print("\nAperçu :")
    print(variables.head(10).to_string(index=False))


if __name__ == "__main__":
    main()
