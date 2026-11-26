#!/usr/bin/env python3
"""Simulateur d'événements de chute (vraies chutes et fausses alertes) au format JSON.

lancer simulateur :
    python simulator.py -n 20                       # 20 events sur stdout (JSON Lines)
    python simulator.py -n 1000 --ratio-vraies 0.3 --seed 42 -o events.jsonl
    python simulator.py -n 50 --avec-label          # ajoute "verite_terrain" pour évaluer un détecteur -> taaweni fel testing
    python simulator.py --temps-reel --intervalle 2 # flux continu (Ctrl+C pour arrêter)
"""

#loi normale li krineha amnewel is used 

import argparse #to create command lines
import json
import random
import sys
import time
import uuid 
from datetime import datetime, timedelta, timezone

# Profils statistiques : (moyenne, écart-type, min, max) pour chaque champ.
#lezem nbadlouhom kif ijiwni les valeurs reelles men and eya+shahd
PROFILS = {
    "vraie": {
        "confiance":         (0.90, 0.07, 0.60, 0.99),
        "duree_sol_s":       (15.0, 8.0, 3.0, 60.0),
        "vitesse_descente":  (2.4, 0.5, 1.2, 4.0),
        "mouvement_apres_chute": (0.06, 0.05, 0.0, 0.30),
    },
    "fausse": {
        "confiance":         (0.55, 0.15, 0.10, 0.90),
        "duree_sol_s":       (1.5, 1.2, 0.1, 6.0),
        "vitesse_descente":  (0.7, 0.35, 0.1, 1.8),
        "mouvement_apres_chute": (0.80, 0.40, 0.20, 2.0),
    },
}

CHAMBRES = [f"chambre{n}" for n in range(1, 21)]


def tirer(profil, champ, rng):
    moy, ecart, vmin, vmax = PROFILS[profil][champ]
    return min(vmax, max(vmin, rng.gauss(moy, ecart))) 
#rng -> random number generator, gauss -> normal distribution, min/max to keep within bounds


def generer_event(rng, est_vraie, horodatage=None, chambre=None):
    profil = "vraie" if est_vraie else "fausse"
    chambre = chambre or rng.choice(CHAMBRES)
    horodatage = horodatage or datetime.now(timezone.utc)
    return {
        "version": 1,
        "id": uuid.UUID(int=rng.getrandbits(128)).hex[:6],
        "source": f"vision_ch{chambre.removeprefix('chambre')}",
        "chambre": chambre,
        "horodatage": horodatage.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "confiance": round(tirer(profil, "confiance", rng), 2),
        "duree_sol_s": round(tirer(profil, "duree_sol_s", rng), 1),
        "vitesse_descente": round(tirer(profil, "vitesse_descente", rng), 1),
        "mouvement_apres_chute": round(tirer(profil, "mouvement_apres_chute", rng), 2),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-n", type=int, default=10, help="nombre d'événements (défaut 10)")
    p.add_argument("--ratio-vraies", type=float, default=0.3, help="proportion de vraies chutes (défaut 0.3)")
    p.add_argument("--seed", type=int, default=None, help="graine pour reproduire les données")
    p.add_argument("-o", "--sortie", default=None, help="fichier de sortie (défaut : stdout)")
    p.add_argument("--avec-label", action="store_true", help="ajoute le champ verite_terrain (vraie/fausse)")
    p.add_argument("--temps-reel", action="store_true", help="émet en continu avec l'heure actuelle")
    p.add_argument("--intervalle", type=float, default=1.0, help="secondes entre events en mode temps réel")
    args = p.parse_args()

    rng = random.Random(args.seed)
    out = open(args.sortie, "w", encoding="utf-8") if args.sortie else sys.stdout

    def emettre(ev, vraie):
        if args.avec_label:
            ev["verite_terrain"] = "vraie" if vraie else "fausse"
        out.write(json.dumps(ev, ensure_ascii=False) + "\n")
        out.flush()

    try:
        if args.temps_reel:
            while True:
                vraie = rng.random() < args.ratio_vraies
                emettre(generer_event(rng, vraie), vraie)
                time.sleep(args.intervalle)
        else:
            t = datetime.now(timezone.utc) - timedelta(seconds=args.n * 30) #Calcule un point de départ dans le passé (en UTC) en reculant de 30 secondes × nombre d'événements
            for _ in range(args.n):
                t += timedelta(seconds=rng.randint(5, 60)) #Fait avancer l'horloge simulée t d'un délai aléatoire compris entre 5 et 60 secondes à chaque tour, donnant un espacement réaliste aux événements.
                vraie = rng.random() < args.ratio_vraies
                emettre(generer_event(rng, vraie, horodatage=t), vraie)
    except KeyboardInterrupt:
        pass
    finally:
        if args.sortie:
            out.close()


if __name__ == "__main__":
    main()