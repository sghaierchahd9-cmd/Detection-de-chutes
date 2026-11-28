"""Attaque simulée « canal_interdit » : un équipement publie hors de ses droits.

À UTILISER UNIQUEMENT DANS LE LABO ISOLÉ, contre ton propre broker local.

Scénario : l'agent vision_chNN ne devrait publier que sur
site/chambreNN/chute et agents/vision_chNN/# (contrat §6). Un équipement
piraté tente de publier ailleurs : sur le topic de décision (réservé à
verif), sur la chambre d'un autre agent, ou sur un topic de sécurité.

Sur TON broker local, sans ACL, ces publications passent : c'est normal,
le but ici est de fabriquer des données étiquetées « canal_interdit » pour
entraîner ton modèle à distinguer ce profil du trafic normal (beaucoup de
canaux différents, rarement utilisés). Sur le VRAI broker, ces messages
seront bloqués et c'est le compteur de refus de P7 qui les révèlera :
garde cette distinction en tête pour la tâche 9 (intégration).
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
HOTES_AUTORISES = {"localhost", "127.0.0.1"}
JOURNAL = "donnees/attaques.csv"

# Topics hors des droits de vision_chNN, piochés au hasard pendant l'attaque.
# Volontairement variés : un vrai agent piraté tâtonnerait plusieurs canaux.
TOPICS_INTERDITS = [
    "site/{autre}/chute",        # usurpe la chambre d'un autre agent
    "site/{chambre}/decision",   # réservé à verif
    "securite/alerte",           # réservé à securite
    "securite/isolement",        # réservé à securite
    "supervision/alerte_technique",  # réservé à supervision
]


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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--equipement", default="vision_ch12",
                   help="agent piraté dont on usurpe l'identité")
    p.add_argument("--chambre", default="chambre12", help="sa propre chambre")
    p.add_argument("--autre-chambre", default="chambre13",
                   help="chambre d'un autre agent, visée abusivement")
    p.add_argument("--rythme", type=float, default=2,
                   help="tentatives par seconde (normal : 0 sur ces canaux)")
    p.add_argument("--duree", type=int, default=20, help="secondes")
    args = p.parse_args()

    if HOST not in HOTES_AUTORISES:
        raise SystemExit(f"Refusé : {HOST} n'est pas le labo local.")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f"attaquant_{args.equipement}_canal")
    client.tls_set(ca_certs=os.getenv("TLS_CA", "/certs/ca.crt"),
                   certfile=os.getenv("TLS_CERT", f"/certs/{args.equipement}.crt"),
                   keyfile=os.getenv("TLS_KEY", f"/certs/{args.equipement}.key"))
    client.connect(HOST, PORT)
    client.loop_start()

    topics = [t.format(autre=args.autre_chambre, chambre=args.chambre)
              for t in TOPICS_INTERDITS]
    print(f"Canal interdit depuis {args.equipement} vers {len(topics)} topics, "
          f"{args.rythme}/s pendant {args.duree} s")

    t_debut = time.time()
    fin = t_debut + args.duree
    intervalle = 1.0 / args.rythme
    prochain = t_debut
    envoyes = 0
    i = 0
    try:
        while time.time() < fin:
            if time.time() >= prochain:
                topic = topics[i % len(topics)]  # on tourne sur la liste des canaux
                client.publish(topic,
                               message(args.equipement, chambre=args.chambre,
                                       commentaire="tentative hors ACL"),
                               qos=1)
                envoyes += 1
                i += 1
                prochain += intervalle
            else:
                time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        t_fin = time.time()
        client.loop_stop()
        client.disconnect()
        noter_attaque("canal_interdit", args.equipement, t_debut, t_fin,
                      f"rythme={args.rythme}/s;topics={len(topics)}")
        print(f"Terminé : {envoyes} tentatives en {t_fin - t_debut:.1f} s. "
              f"Journal : {JOURNAL}")


if __name__ == "__main__":
    main()
