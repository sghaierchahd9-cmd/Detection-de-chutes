"""Attaque simulée « connexions_multiples » : un équipement se reconnecte sans arrêt.

À UTILISER UNIQUEMENT DANS LE LABO ISOLÉ, contre ton propre broker local.

Scénario : un équipement compromis (ou mal configuré) ouvre puis ferme sa
connexion au broker en boucle, parfois plusieurs fois par seconde. C'est le
genre de comportement qu'un firmware piraté ou un script bogué peut produire :
chaque connexion/déconnexion est elle-même un évènement anormal, même si les
messages envoyés entre deux connexions semblent normaux.

Contrairement au flood (beaucoup de messages) ou au canal interdit (mauvais
topics), ici le signal est le RYTHME DES CONNEXIONS elles-mêmes. C'est
pourquoi P7 a été interrogé sur un moyen de compter les connexions par
équipement (voir le point resté ouvert sur $SYS ou un compteur par CN) :
sans cette donnée, ton modèle ne verra cette attaque qu'indirectement, à
travers les status/heartbeats qui se répètent de façon inhabituelle.
"""
import argparse
import csv
import json
import os
import time
import uuid
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

HOST = os.getenv("MQTT_HOST", "localhost")
PORT = int(os.getenv("MQTT_PORT", "1883"))
HOTES_AUTORISES = {"localhost", "127.0.0.1"}
JOURNAL = "donnees/attaques.csv"


def iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def message(equipement, **champs):
    return json.dumps({"version": 1, "id": uuid.uuid4().hex[:6],
                       "source": equipement, "horodatage": iso(), **champs})


def noter_attaque(type_attaque, equipement, t_debut, t_fin, params):
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    nouveau = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nouveau:
            w.writerow(["type", "equipement", "t_debut", "t_fin", "parametres"])
        w.writerow([type_attaque, equipement, f"{t_debut:.3f}", f"{t_fin:.3f}", params])


def une_connexion(client_id, host, port, publier_status):
    """Ouvre une connexion, publie éventuellement un status, puis se déconnecte.

    Chaque appel crée un NOUVEAU client MQTT : c'est ce qui force une
    poignée de main TCP/MQTT complète à chaque fois, et donc un vrai
    évènement de connexion côté broker, pas une simple re-souscription.
    """
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    c.connect(host, port)
    c.loop_start()
    if publier_status:
        c.publish(f"agents/{client_id}/status",
                  message(client_id, etat="en_ligne"), qos=1, retain=True)
    time.sleep(0.2)  # laisse le temps à la connexion et à la publication de partir
    c.disconnect()
    c.loop_stop()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--equipement", default="vision_ch12",
                   help="agent piraté dont on usurpe l'identité")
    p.add_argument("--rythme", type=float, default=3,
                   help="connexions par seconde (normal : une seule, stable)")
    p.add_argument("--duree", type=int, default=20, help="secondes")
    args = p.parse_args()

    if HOST not in HOTES_AUTORISES:
        raise SystemExit(f"Refusé : {HOST} n'est pas le labo local.")

    print(f"Connexions multiples pour {args.equipement} : "
          f"{args.rythme}/s pendant {args.duree} s")

    t_debut = time.time()
    fin = t_debut + args.duree
    intervalle = 1.0 / args.rythme
    compteur = 0
    try:
        while time.time() < fin:
            # Un client_id légèrement différent à chaque fois (suffixe
            # incrémental) pour ne pas se heurter au conflit de client_id
            # vu plus tôt (deux connexions de même id s'expulsent l'une
            # l'autre) : ici on veut VRAIMENT plusieurs connexions qui se
            # succèdent, pas une bataille entre deux clients identiques.
            une_connexion(f"{args.equipement}_c{compteur}", HOST, PORT,
                         publier_status=True)
            compteur += 1
            time.sleep(max(0, intervalle - 0.2))  # 0.2 s déjà passées dans la connexion
    except KeyboardInterrupt:
        pass
    finally:
        t_fin = time.time()
        noter_attaque("connexions_multiples", args.equipement, t_debut, t_fin,
                      f"rythme={args.rythme}/s;connexions={compteur}")
        print(f"Terminé : {compteur} connexions en {t_fin - t_debut:.1f} s. "
              f"Journal : {JOURNAL}")


if __name__ == "__main__":
    main()