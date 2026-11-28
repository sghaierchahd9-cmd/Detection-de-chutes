"""Flotte d'agents simulés : trafic MQTT normal conforme au contrat v1.0."""
import argparse
import heapq
import itertools
import json
import os
import random
import time
import uuid
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

HOST = os.getenv("MQTT_HOST", "localhost")
PORT = int(os.getenv("MQTT_PORT", "8883"))
HEARTBEAT_S = 5.0
AGENTS_DE_FOND = ["verif", "comm", "supervision", "isolement"]


def iso(ts=None):
    dt = datetime.fromtimestamp(ts, timezone.utc) if ts else datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def msg(source, identifiant=None, **champs):
    corps = {"version": 1, "id": identifiant or uuid.uuid4().hex[:6],
             "source": source, "horodatage": iso(), **champs}
    return json.dumps(corps)


class Agent:
    def __init__(self, nom):
        self.nom = nom
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=nom)
        self.client.tls_set(ca_certs=os.getenv("TLS_CA", "/certs/ca.crt"),
                            certfile=os.getenv("TLS_CERT_DIR", "/certs") + f"/{nom}.crt",
                            keyfile=os.getenv("TLS_KEY_DIR", "/certs") + f"/{nom}.key")
        self.client.will_set(f"agents/{nom}/status",
                             msg(nom, etat="hors_ligne"), qos=1, retain=True)
        self.client.on_connect = self.on_connect

    def on_connect(self, client, userdata, flags, reason_code, properties):
        # republié à chaque (re)connexion, comme l'exige le contrat §4.5
        client.publish(f"agents/{self.nom}/status",
                       msg(self.nom, etat="en_ligne"), qos=1, retain=True)

    def start(self):
        self.client.connect(HOST, PORT)
        self.client.loop_start()

    def stop(self):
        #Publie « hors_ligne » avant de se déconnecter proprement."""
        info = self.client.publish(f"agents/{self.nom}/status",
                               msg(self.nom, etat="hors_ligne"), qos=1, retain=True)
        info.wait_for_publish()
        self.client.disconnect()
        self.client.loop_stop()

    def heartbeat(self):
        self.client.publish(f"agents/{self.nom}/heartbeat",
                            msg(self.nom, etat="ok"), qos=0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--chambres", default="12,13,14", help="ex. 12,13,14")
    p.add_argument("--duree", type=int, default=0, help="secondes, 0 = sans fin")
    p.add_argument("--chutes-par-heure", type=float, default=2.0, help="par chambre")
    p.add_argument("--sans-fond", action="store_true",
                   help="ne pas simuler verif, comm, supervision, isolement")
    p.add_argument("--graine", type=int, help="pour reproduire un scénario")
    args = p.parse_args()
    if args.graine is not None:
        random.seed(args.graine)

    chambres = [c.strip() for c in args.chambres.split(",") if c.strip()]
    visions = {c: Agent(f"vision_ch{c}") for c in chambres}
    fond = {} if args.sans_fond else {n: Agent(n) for n in AGENTS_DE_FOND}
    verif = fond.get("verif")
    agents = list(visions.values()) + list(fond.values())

    heap, compteur = [], itertools.count()

    def planifier(delai, fn):
        heapq.heappush(heap, (time.time() + delai, next(compteur), fn))

    def tick_heartbeat(a):
        a.heartbeat()
        planifier(HEARTBEAT_S + random.uniform(-0.1, 0.1), lambda: tick_heartbeat(a))

    def decision(c, id_chute, t_detection):
        verdict = random.choices(["alerte_confirmee", "alerte_rejetee"], [0.7, 0.3])[0]
        verif.client.publish(
            f"site/chambre{c}/decision",
            msg("verif", ref_id=id_chute, chambre=f"chambre{c}", decision=verdict,
                score=round(random.uniform(0.5, 0.99), 2), t_detection=iso(t_detection)),
            qos=1)

    def chute(c, a):
        t = time.time()
        id_chute = uuid.uuid4().hex[:6]
        a.client.publish(
            f"site/chambre{c}/chute",
            msg(a.nom, identifiant=id_chute, chambre=f"chambre{c}",
                confiance=round(random.uniform(0.85, 0.99), 2),
                duree_sol_s=round(random.uniform(3, 8), 1),
                vitesse_descente=round(random.uniform(1.2, 2.5), 1),
                mouvement_apres_chute=round(random.uniform(0, 0.15), 2)),
            qos=1)
        if verif:
            planifier(random.uniform(2.5, 3.5), lambda: decision(c, id_chute, t))

    def tick_chute(c, a):
        chute(c, a)
        planifier(random.expovariate(args.chutes_par_heure / 3600),
                  lambda: tick_chute(c, a))

    for a in agents:
        a.start()
        planifier(random.uniform(0, HEARTBEAT_S), lambda a=a: tick_heartbeat(a))
    if args.chutes_par_heure > 0:
        for c, a in visions.items():
            planifier(random.expovariate(args.chutes_par_heure / 3600),
                      lambda c=c, a=a: tick_chute(c, a))

    print(f"{len(agents)} agents lancés sur {HOST}:{PORT}. Ctrl+C pour arrêter.")
    fin = time.time() + args.duree if args.duree else None
    try:
        while fin is None or time.time() < fin:
            if heap and heap[0][0] <= time.time():
                _, _, fn = heapq.heappop(heap)
                fn()
            else:
                time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        for a in agents:
            a.stop()


if __name__ == "__main__":
    main()
