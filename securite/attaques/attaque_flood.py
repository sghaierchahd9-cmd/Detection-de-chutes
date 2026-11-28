"""Attaque simulée « flood_messages » : un équipement compromis inonde le broker.

À UTILISER UNIQUEMENT DANS LE LABO ISOLÉ, contre ton propre broker local.
Le script refuse de viser une autre machine que localhost.

Scénario : la passerelle d'une chambre (agent vision_chNN) est piratée et
publie des messages à un rythme anormal sur son propre canal heartbeat.
Le script note l'attaque (heure de début et de fin) dans un journal, pour
étiqueter ensuite les données enregistrées.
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
PORT = int(os.getenv("MQTT_PORT", "8883"))

# Machines acceptées : garde-fou pour ne jamais viser autre chose que le labo local.
HOTES_AUTORISES = {"localhost", "127.0.0.1"}

JOURNAL = "donnees/attaques.csv"


def iso():
    """Heure actuelle au format ISO 8601 UTC, comme exige le contrat (§1)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def message(equipement):
    """Fabrique un faux heartbeat conforme au contrat, au nom de l'équipement piraté."""
    return json.dumps({"version": 1, "id": uuid.uuid4().hex[:6],
                       "source": equipement, "horodatage": iso(), "etat": "ok"})


def noter_attaque(type_attaque, equipement, t_debut, t_fin, params):
    """Ajoute une ligne au journal des attaques (créé avec son en-tête si besoin).

    Les heures sont en secondes epoch, comme la colonne t_reception de
    l'enregistreur : on pourra donc retrouver quels messages tombent
    pendant l'attaque.
    """
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    nouveau = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nouveau:
            w.writerow(["type", "equipement", "t_debut", "t_fin", "parametres"])
        w.writerow([type_attaque, equipement, f"{t_debut:.3f}", f"{t_fin:.3f}", params])


def main():
    """Lance le flood : publie à cadence élevée pendant la durée demandée."""
    p = argparse.ArgumentParser()
    p.add_argument("--equipement", default="vision_ch12",
                   help="agent piraté dont on usurpe l'identité")
    p.add_argument("--rythme", type=float, default=50,
                   help="messages par seconde (normal : 0,2)")
    p.add_argument("--duree", type=int, default=20, help="secondes")
    args = p.parse_args()

    # Garde-fou : labo isolé seulement.
    if HOST not in HOTES_AUTORISES:
        raise SystemExit(f"Refusé : {HOST} n'est pas le labo local. "
                         "Les attaques simulées restent sur localhost.")

    # Identifiant de connexion DIFFÉRENT de celui de l'agent légitime : avec le
    # même, le broker déconnecterait la vraie caméra simulée.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"attaquant_{args.equipement}")
    client.tls_set(ca_certs=os.getenv("TLS_CA", "/certs/ca.crt"),
                   certfile=os.getenv("TLS_CERT", f"/certs/{args.equipement}.crt"),
                   keyfile=os.getenv("TLS_KEY", f"/certs/{args.equipement}.key"))
    client.connect(HOST, PORT)
    client.loop_start()

    topic = f"agents/{args.equipement}/heartbeat"
    intervalle = 1.0 / args.rythme
    print(f"Flood sur {topic} : {args.rythme} msg/s pendant {args.duree} s")

    t_debut = time.time()
    fin = t_debut + args.duree
    prochain = t_debut
    envoyes = 0
    try:
        while time.time() < fin:
            # Cadence tenue par le calendrier, pas par time.sleep : sous Windows,
            # une pause fait au moins environ 15 ms, ce qui plafonnerait le rythme.
            if time.time() >= prochain:
                client.publish(topic, message(args.equipement), qos=0)
                envoyes += 1
                prochain += intervalle
            else:
                time.sleep(0)
    except KeyboardInterrupt:
        pass  # Ctrl+C : on note quand même l'attaque jusqu'à l'arrêt
    finally:
        t_fin = time.time()
        client.loop_stop()
        client.disconnect()
        noter_attaque("flood_messages", args.equipement, t_debut, t_fin,
                      f"rythme={args.rythme}/s")
        print(f"Terminé : {envoyes} messages en {t_fin - t_debut:.1f} s "
              f"({envoyes / (t_fin - t_debut):.0f} msg/s). Journal : {JOURNAL}")


if __name__ == "__main__":
    main()
