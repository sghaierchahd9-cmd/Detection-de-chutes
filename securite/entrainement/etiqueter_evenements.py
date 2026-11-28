"""Construit un CSV d'événements étiquetés depuis les captures existantes.

Les captures de test sans correspondance temporelle exacte restent
``non_etiquete`` : le script ne crée pas de faux exemples d'attaque.
"""
import csv
from pathlib import Path


DOSSIER = Path(__file__).resolve().parents[1] / "donnees"
SORTIE = DOSSIER / "evenements_etiquetes.csv"
CAPTURES = (
    "trafic_20261127_161549.csv",
    "normal_3ch.csv",
    "mon_fichier.csv",
    "test_flood.csv",
    "test_canal.csv",
)


def lire_attaques():
    with (DOSSIER / "attaques.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def etiqueter(ligne, attaques, fichier):
    timestamp = float(ligne["t_reception"])
    if ligne.get("etiquette") == "normal":
        return "normal", "capture_etiquetee_normal"
    for attaque in attaques:
        debut, fin = float(attaque["t_debut"]), float(attaque["t_fin"])
        if (debut <= timestamp <= fin
                and ligne.get("source") == attaque["equipement"]):
            return attaque["type"], "intervalle_attaque_et_source_correspondants"
    return "non_etiquete", f"capture_{fichier}_sans_label_evenement"


def main():
    attaques = lire_attaques()
    colonnes = ("t_reception", "topic", "source", "taille_octets", "qos",
                "retained", "label", "preuve_label", "capture_source")
    with SORTIE.open("w", encoding="utf-8", newline="") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=colonnes)
        writer.writeheader()
        for fichier in CAPTURES:
            with (DOSSIER / fichier).open(encoding="utf-8-sig", newline="") as f_in:
                for ligne in csv.DictReader(f_in):
                    label, preuve = etiqueter(ligne, attaques, fichier)
                    writer.writerow({
                        **{champ: ligne.get(champ, "") for champ in colonnes[:6]},
                        "label": label,
                        "preuve_label": preuve,
                        "capture_source": fichier,
                    })
    print(f"Événements étiquetés écrits dans {SORTIE}")


if __name__ == "__main__":
    main()
