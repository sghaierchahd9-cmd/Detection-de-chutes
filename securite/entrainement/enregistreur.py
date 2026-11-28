"""Enregistreur de trafic MQTT : écrit chaque message reçu dans un fichier CSV.

Ce script joue le rôle de l'oreille de l'Agent Sécurité : il s'abonne à
site/# et agents/# (les droits de lecture de `securite`, contrat §6) et note
pour chaque message de quoi calculer plus tard les variables par fenêtre de 10 s.

Colonnes du CSV :
  t_reception    heure de réception sur CETTE machine, en secondes avec
                 millisecondes (epoch). C'est elle qui sert aux calculs, pas
                 l'horodatage du message, qui n'a qu'une précision d'une seconde.
  topic          canal du message
  source         agent émetteur (champ "source" du JSON, sinon déduit du topic)
  taille_octets  taille du contenu du message
  qos            QoS avec lequel le message a été livré
  retained       1 si c'est un ancien message gardé par le broker et rejoué à
                 la connexion (à exclure du trafic normal), 0 sinon
"""
import argparse
import csv
import json
import os
import ssl
import time
from datetime import datetime

import paho.mqtt.client as mqtt

# Adresse du broker : modifiable via l'environnement, sans toucher au code.
HOST = os.getenv("MQTT_HOST", "localhost")
PORT = int(os.getenv("MQTT_PORT", "8883"))
USE_TLS = True

# Canaux que l'agent Sécurité a le droit de lire (contrat §6).
ABONNEMENTS = ["site/#", "agents/#"]

# On force l'écriture sur disque toutes les N secondes : si le script est tué
# brutalement, on ne perd que quelques secondes de données.
FLUSH_TOUTES_LES_S = 5


def deviner_source(topic, charge):
    """Retrouve l'agent émetteur d'un message.

    On lit d'abord le champ "source" du JSON (obligatoire d'après le contrat).
    Si le message est illisible ou sans source, on se rabat sur le topic :
    pour agents/{agent}/..., l'agent est le deuxième segment. Sinon "inconnu".
    Un message sans source valide est lui-même un signal intéressant, d'où le
    repli explicite plutôt qu'une erreur.
    """
    try:
        source = json.loads(charge).get("source")
        if source:
            return source
    except (ValueError, AttributeError):
        pass
    morceaux = topic.split("/")
    if morceaux[0] == "agents" and len(morceaux) > 1:
        return morceaux[1]
    return "inconnu"


def main():
    """Point d'entrée : crée le fichier CSV, se connecte et écrit les messages reçus."""
    # --- Options de la ligne de commande -----------------------------------
    p = argparse.ArgumentParser()
    p.add_argument("--sortie", default=None,
                   help="fichier CSV (défaut : donnees/trafic_AAAAMMJJ_HHMMSS.csv)")
    p.add_argument("--duree", type=int, default=0, help="secondes, 0 = sans fin")
    p.add_argument("--etiquette", default="normal",
                   help="étiquette ajoutée à chaque ligne (normal, flood...)")
    args = p.parse_args()

        # --- Fichier de sortie -------------------------------------------------
    chemin = args.sortie or f"donnees/trafic_{datetime.now():%Y%m%d_%H%M%S}.csv"
    # Crée le dossier du fichier s'il n'existe pas (que --sortie soit donné ou non)
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    fichier = open(chemin, "w", newline="", encoding="utf-8")
    ecrivain = csv.writer(fichier)
    ecrivain.writerow(["t_reception", "topic", "source", "taille_octets",
                       "qos", "retained", "etiquette"])

    # Compteurs affichés à la fin, pour vérifier d'un coup d'oeil.
    stats = {"messages": 0, "retained": 0}

    # --- Client MQTT ----------------------------------------------------------
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="securite_enregistreur")
    if USE_TLS:
        client.tls_set(ca_certs=os.getenv("MQTT_CA", os.getenv("TLS_CA", "/certs/ca.crt")),
                       certfile=os.getenv("MQTT_CERT", os.getenv("TLS_CERT", "/certs/securite.crt")),
                       keyfile=os.getenv("MQTT_KEY", os.getenv("TLS_KEY", "/certs/securite.key")),
                       tls_version=ssl.PROTOCOL_TLS_CLIENT)

    def on_connect(client, userdata, flags, reason_code, properties):
        """Appelée à chaque connexion ou reconnexion : (ré)abonne aux canaux.

        S'abonner ici, et pas une seule fois au démarrage, garantit que
        l'abonnement revient automatiquement après une coupure du broker.
        L'abonnement en QoS 1 conserve le QoS d'origine des messages
        (alertes en 1, heartbeats en 0) dans la colonne qos.
        """
        print("Connecté au broker :", reason_code)
        for sujet in ABONNEMENTS:
            client.subscribe(sujet, qos=1)

    def on_message(client, userdata, msg):
        """Appelée à chaque message reçu : note une ligne dans le CSV.

        L'heure est prise AVANT tout traitement pour rester la plus proche
        possible de l'instant réel d'arrivée.
        """
        t = time.time()
        ecrivain.writerow([f"{t:.3f}", msg.topic,
                           deviner_source(msg.topic, msg.payload),
                           len(msg.payload), msg.qos, int(msg.retain),
                           args.etiquette])
        stats["messages"] += 1
        stats["retained"] += int(msg.retain)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(HOST, PORT)
    client.loop_start()

    print(f"Enregistrement dans {chemin} (Ctrl+C pour arrêter)")

    # --- Boucle principale ------------------------------------------------------
    # Le travail est fait par les callbacks ; cette boucle attend la fin,
    # force régulièrement l'écriture sur disque et affiche l'avancement.
    debut = time.time()
    try:
        while not args.duree or time.time() - debut < args.duree:
            time.sleep(FLUSH_TOUTES_LES_S)
            fichier.flush()
            print(f"  {stats['messages']} messages enregistrés")
    except KeyboardInterrupt:
        pass  # Ctrl+C : on sort proprement
    finally:
        client.loop_stop()
        client.disconnect()
        fichier.close()
        print(f"Terminé : {stats['messages']} messages "
              f"dont {stats['retained']} retained, dans {chemin}")


if __name__ == "__main__":
    main()
