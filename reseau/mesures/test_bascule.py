"""Test de basculement (P5, tâche 6) : « aucune alerte ne doit se perdre ».

Un publieur envoie des messages numérotés (QoS 1, comme les alertes) et un
abonné les reçoit, tous deux via la VIP du broker. Pendant le test, on provoque
une panne (broker ou HAProxy). À la fin on compte :
  - les messages perdus (numéros jamais reçus)
  - les doublons (QoS 1 = « au moins une fois », un doublon est normal)
  - le temps de reprise (déconnexion -> reconnexion) de chaque client
  - la latence max d'un message pendant la panne

Exemples :
  python3 test_bascule.py --hote 10.10.30.10 --duree 40 \
      --panne-a 10 --cmd-panne "docker exec clab-gl3-broker1 pkill mosquitto"
  python3 test_bascule.py --hote 10.10.30.10 --port 8883 --ca ca.crt --cert c.crt --cle c.key
"""
import argparse
import csv
import json
import subprocess
import sys
import threading
import time
import uuid

import paho.mqtt.client as mqtt


def creer_client(nom, args, propre=True):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=nom, clean_session=propre)
    c.tls_set(ca_certs=args.ca, certfile=args.cert, keyfile=args.cle)
    c.reconnect_delay_set(min_delay=1, max_delay=2)
    c.max_queued_messages_set(0)          # 0 = file illimitée pendant la coupure
    return c


class Suivi:
    def __init__(self, nom):
        self.nom = nom
        self.coupures = []                 # [(t_deconnexion, t_reconnexion)]
        self._t_coupure = None

    def deconnecte(self):
        if self._t_coupure is None:
            self._t_coupure = time.time()

    def connecte(self):
        if self._t_coupure is not None:
            self.coupures.append((self._t_coupure, time.time()))
            self._t_coupure = None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--hote", default="10.10.30.10")
    p.add_argument("--port", type=int, default=8883)
    p.add_argument("--ca", default="/gl3/certs-test/ca.crt")
    p.add_argument("--cert", default="/gl3/certs-test/test_bascule.crt")
    p.add_argument("--cle", default="/gl3/certs-test/test_bascule.key")
    p.add_argument("--topic", default="test/bascule")
    p.add_argument("--duree", type=float, default=40, help="durée d'envoi (s)")
    p.add_argument("--debit", type=float, default=10, help="messages par seconde")
    p.add_argument("--panne-a", type=float, help="seconde où lancer --cmd-panne")
    p.add_argument("--cmd-panne", help="commande shell qui provoque la panne")
    p.add_argument("--retour-a", type=float, help="seconde où lancer --cmd-retour")
    p.add_argument("--cmd-retour", help="commande shell qui répare")
    p.add_argument("--csv", help="fichier CSV des messages reçus")
    args = p.parse_args()

    run = uuid.uuid4().hex[:6]              # identifiant de CE test (ignore les anciens messages)
    recus = {}                              # seq -> [t_reception, ...]
    t_envoi = {}
    verrou = threading.Lock()
    s_sub, s_pub = Suivi("abonné"), Suivi("publieur")
    pret = threading.Event()

    # ---------------- abonné (session persistante : le broker garde ses messages)
    sub = creer_client("test_bascule_sub", args, propre=False)

    def sub_connect(c, u, f, rc, pr=None):
        if rc.is_failure:
            return
        c.subscribe(args.topic, qos=1)
        s_sub.connecte()
        pret.set()

    def sub_message(c, u, m):
        try:
            d = json.loads(m.payload)
            seq = d["seq"]
        except (ValueError, KeyError, TypeError):
            return
        if d.get("run") != run:             # message resté d'un test précédent
            return
        with verrou:
            recus.setdefault(seq, []).append(time.time())

    sub.on_connect = sub_connect
    sub.on_disconnect = lambda *a: s_sub.deconnecte()
    sub.on_message = sub_message
    sub.connect_async(args.hote, args.port, keepalive=10)
    sub.loop_start()

    # ---------------- publieur
    pub = creer_client("test_bascule_pub", args)
    pub.on_connect = lambda c, u, f, rc, pr=None: (not rc.is_failure) and s_pub.connecte()
    pub.on_disconnect = lambda *a: s_pub.deconnecte()
    pub.connect_async(args.hote, args.port, keepalive=10)
    pub.loop_start()

    if not pret.wait(15):
        print(f"ERREUR : impossible de joindre {args.hote}:{args.port}")
        sys.exit(2)
    time.sleep(1)

    def planifier(t, cmd, quoi):
        if t is None or not cmd:
            return
        def go():
            time.sleep(t)
            print(f"  t={t:>5.1f}s  {quoi} : {cmd}")
            subprocess.run(cmd, shell=True)
        threading.Thread(target=go, daemon=True).start()

    print(f"Envoi de {int(args.duree * args.debit)} messages ({args.debit}/s) vers {args.hote}:{args.port}")
    debut = time.time()
    planifier(args.panne_a, args.cmd_panne, "PANNE")
    planifier(args.retour_a, args.cmd_retour, "RETOUR")
    n = 0
    while time.time() - debut < args.duree:
        n += 1
        t_envoi[n] = time.time()
        pub.publish(args.topic, json.dumps({"run": run, "seq": n, "t": t_envoi[n]}), qos=1)
        time.sleep(max(0, debut + n / args.debit - time.time()))

    # on laisse le temps aux messages en file d'arriver
    attente_fin = time.time() + 20
    while time.time() < attente_fin:
        with verrou:
            if all(i in recus for i in range(1, n + 1)):
                break
        time.sleep(0.5)
    pub.loop_stop(); sub.loop_stop()

    perdus = [i for i in range(1, n + 1) if i not in recus]
    doublons = sum(len(v) - 1 for v in recus.values())
    latences = [recus[i][0] - t_envoi[i] for i in recus if i in t_envoi]

    print("\n================ RÉSULTAT ================")
    print(f"messages envoyés      : {n}")
    print(f"messages reçus        : {len(recus)}")
    print(f"PERDUS                : {len(perdus)} {perdus[:20] if perdus else ''}")
    print(f"doublons (QoS 1)      : {doublons}")
    if latences:
        latences.sort()
        print(f"latence médiane       : {latences[len(latences)//2]*1000:.1f} ms")
        print(f"latence max           : {latences[-1]*1000:.1f} ms (message pendant la panne)")
    for s in (s_pub, s_sub):
        for (a, b) in s.coupures:
            print(f"reprise {s.nom:<9}     : {b - a:.2f} s (coupé à t={a - debut:.1f}s)")
    if not s_pub.coupures and not s_sub.coupures:
        print("aucune coupure vue par les clients")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["seq", "t_envoi", "t_reception", "latence_ms"])
            for i in range(1, n + 1):
                tr = recus.get(i, [None])[0]
                w.writerow([i, t_envoi[i], tr, round((tr - t_envoi[i]) * 1000, 1) if tr else ""])
        print(f"détail : {args.csv}")
    sys.exit(0 if not perdus else 1)


if __name__ == "__main__":
    main()
