"""Attaque simulée « scan_ports » : scan nmap du broker, depuis le labo isolé.

À UTILISER UNIQUEMENT DANS LE LABO ISOLÉ.

Contrairement aux trois autres attaques (flood, canal interdit, connexions
multiples), ce n'est PAS un script MQTT : nmap est un vrai outil de scan
réseau, et c'est lui qui génère le trafic à détecter. C'est aussi
l'attaque dont s'occupe directement P4 : Suricata lit ce trafic et écrit
ses alertes dans eve.json (contrat, chaîne de défense). Ce script sert
surtout à :
  1. lancer le scan au bon moment ;
  2. noter l'heure de début et de fin dans le même journal que tes autres
     attaques, pour pouvoir aligner tes données MQTT avec le scan ;
  3. si Suricata/eve.json n'est pas encore accessible (le cas probable en
     semaine 3), simuler toi-même un flux d'alertes eve.json minimal, pour
     pouvoir développer et tester la lecture de ce fichier sans attendre P4.

Prérequis : nmap installé (https://nmap.org/download.html, ou
`winget install Insecure.Nmap` sous Windows) et utilisé UNIQUEMENT contre
ta propre machine (localhost), jamais sur un réseau qui ne t'appartient pas.
"""
import argparse
import csv
import json
import os
import subprocess
import time
from datetime import datetime, timezone

HOTES_AUTORISES = {"localhost", "127.0.0.1"}
JOURNAL = "donnees/attaques.csv"


def iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def noter_attaque(type_attaque, equipement, t_debut, t_fin, params):
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    nouveau = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nouveau:
            w.writerow(["type", "equipement", "t_debut", "t_fin", "parametres"])
        w.writerow([type_attaque, equipement, f"{t_debut:.3f}", f"{t_fin:.3f}", params])


def lancer_nmap(cible, intensite):
    """Lance un scan nmap réel contre `cible` (toujours localhost dans ce script).

    --intensite rapide : scan simple des ports courants (quelques secondes).
    --intensite complet : scan de tous les ports (beaucoup plus long, plus
    visible pour Suricata, plus proche d'une vraie reconnaissance d'attaquant).
    """
    args = ["nmap"]
    args += ["-p", "1-1000"] if intensite == "rapide" else ["-p-"]
    args += ["-T4", cible]
    print("Commande :", " ".join(args))
    resultat = subprocess.run(args, capture_output=True, text=True)
    print(resultat.stdout)
    if resultat.returncode != 0:
        print("nmap a renvoyé une erreur :", resultat.stderr)


def simuler_eve_json(chemin, equipement, ip, duree):
    """Génère un faux eve.json pendant que le scan tourne, en l'absence de P4.

    Format très simplifié, à remplacer par le vrai fichier de P4 dès qu'il
    est accessible (section « Tu reçois de... P4 » du guide). Sert
    uniquement à pouvoir développer et tester la lecture d'eve.json dans
    ton Agent Sécurité sans attendre l'intégration de la tâche 9.
    """
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    fin = time.time() + duree
    with open(chemin, "a", encoding="utf-8") as f:
        while time.time() < fin:
            evenement = {
                "timestamp": iso(),
                "event_type": "alert",
                "src_ip": ip,
                "alert": {"signature": "Possible port scan detected",
                         "category": "Attempted Information Leak"},
            }
            f.write(json.dumps(evenement) + "\n")
            f.flush()
            time.sleep(1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cible", default="localhost",
                   help="toujours localhost dans le labo isolé")
    p.add_argument("--equipement", default="vision_ch12",
                   help="agent associé à l'adresse scannée, pour le journal")
    p.add_argument("--ip", default="10.10.20.10",
                   help="adresse de l'équipement, pour le faux eve.json")
    p.add_argument("--intensite", choices=["rapide", "complet"], default="rapide")
    p.add_argument("--simuler-eve-json", action="store_true",
                   help="génère un eve.json factice en l'absence de celui de P4")
    p.add_argument("--eve-json", default="donnees/eve_simule.json")
    args = p.parse_args()

    if args.cible not in HOTES_AUTORISES:
        raise SystemExit(f"Refusé : {args.cible} n'est pas le labo local.")

    t_debut = time.time()

    if args.simuler_eve_json:
        # Lance la génération du faux eve.json en parallèle du scan, pour
        # qu'elle couvre toute sa durée (nmap peut prendre plusieurs
        # dizaines de secondes en mode complet).
        import threading
        fil = threading.Thread(target=simuler_eve_json,
                               args=(args.eve_json, args.equipement, args.ip, 60),
                               daemon=True)
        fil.start()

    lancer_nmap(args.cible, args.intensite)

    t_fin = time.time()
    noter_attaque("scan_ports", args.equipement, t_debut, t_fin,
                  f"intensite={args.intensite};cible={args.cible}")
    print(f"Scan terminé en {t_fin - t_debut:.1f} s. Journal : {JOURNAL}")
    if args.simuler_eve_json:
        print(f"eve.json simulé dans {args.eve_json} (à remplacer par celui de P4)")


if __name__ == "__main__":
    main()