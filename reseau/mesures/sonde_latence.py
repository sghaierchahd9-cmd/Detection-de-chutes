"""Sonde de latence (P5, tâche 8) — mesure le « transport sécurisé » (budget < 0,5 s).

Mode actif : la sonde publie un message horodaté (QoS 1) et le reçoit elle-même
en retour. Aller-retour (RTT) = tunnel + HAProxy + broker, dans les deux sens.
Le temps « aller » est estimé à RTT / 2 (pas besoin d'horloges synchronisées).

Mode passif (--passif) : écoute les vrais messages du contrat et calcule les
durées entre étapes à partir de t_detection et horodatage (précision 1 s, car
le contrat horodate à la seconde).

Les résultats sont exposés à Prometheus (P7 les affiche dans Grafana) :
  http://<machine>:9105/metrics

Exemples :
  python3 sonde_latence.py --hote 10.10.30.10                  # service continu
  python3 sonde_latence.py --hote 10.10.30.10 --duree 30       # campagne de 30 s puis bilan
  python3 sonde_latence.py --hote 10.10.30.10 --passif         # + étapes du contrat
"""
import argparse
import json
import statistics
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

try:
    from prometheus_client import Counter, Gauge, Histogram, start_http_server
except ImportError:      # la sonde marche aussi sans Prometheus
    start_http_server = None

SEAUX = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10)


def lire_iso(txt):
    try:
        return datetime.strptime(txt, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--hote", default="10.10.30.10")
    p.add_argument("--port", type=int, default=8883)
    p.add_argument("--ca", default="/gl3/certs-test/ca.crt")
    p.add_argument("--cert", default="/gl3/certs-test/sonde_latence.crt")
    p.add_argument("--cle", default="/gl3/certs-test/sonde_latence.key")
    p.add_argument("--nom", default="sonde_latence", help="client_id = CN du certificat")
    p.add_argument("--periode", type=float, default=1.0, help="secondes entre 2 mesures")
    p.add_argument("--duree", type=float, help="campagne : s'arrête après N s et affiche un bilan")
    p.add_argument("--port-metriques", type=int, default=9105)
    p.add_argument("--passif", action="store_true", help="mesure aussi les étapes du contrat")
    p.add_argument("--delai-perte", type=float, default=5.0, help="sans réponse après N s = perdu")
    args = p.parse_args()

    topic = f"test/latence/{args.nom}"
    m = {}
    if start_http_server and not args.duree:
        m["rtt"] = Histogram("gl3_mqtt_rtt_seconds", "Aller-retour MQTT via tunnel+HAProxy+broker", buckets=SEAUX)
        m["aller"] = Gauge("gl3_transport_aller_estime_seconds", "Transport aller estimé (RTT/2)")
        m["perdus"] = Counter("gl3_sonde_messages_perdus_total", "Sondes sans réponse")
        m["connecte"] = Gauge("gl3_sonde_connectee", "1 si la sonde est connectée au broker")
        m["etape"] = Histogram("gl3_etape_seconds", "Durée entre étapes du contrat (précision 1 s)",
                               ["etape"], buckets=SEAUX)
        start_http_server(args.port_metriques)
        print(f"métriques Prometheus : http://0.0.0.0:{args.port_metriques}/metrics")

    en_vol, rtts, perdus = {}, [], 0
    verrou = threading.Lock()
    chutes = {}          # id du message de chute -> instant de réception

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.nom)
    c.tls_set(ca_certs=args.ca, certfile=args.cert, keyfile=args.cle)
    c.reconnect_delay_set(1, 5)

    def on_connect(cl, u, f, rc, pr=None):
        if rc.is_failure:
            print("connexion refusée :", rc); return
        cl.subscribe(topic, qos=1)
        if args.passif:
            cl.subscribe("site/+/chute", qos=1)
            cl.subscribe("site/+/decision", qos=1)
        if "connecte" in m: m["connecte"].set(1)
        print(f"connectée à {args.hote}:{args.port}")

    def on_disconnect(*a):
        if "connecte" in m: m["connecte"].set(0)
        print("déconnectée, reconnexion...")

    def on_message(cl, u, msg):
        maintenant = time.time()
        try:
            d = json.loads(msg.payload)
        except ValueError:
            return
        if msg.topic == topic:
            with verrou:
                t0 = en_vol.pop(d.get("seq"), None)
            if t0 is None:
                return
            rtt = time.perf_counter() - t0
            rtts.append(rtt)
            if "rtt" in m:
                m["rtt"].observe(rtt); m["aller"].set(rtt / 2)
        elif msg.topic.endswith("/chute"):
            chutes[d.get("id")] = maintenant
            t_det = lire_iso(d.get("horodatage"))
            if t_det and "etape" in m:   # passerelle -> serveurs (horloges NTP)
                m["etape"].labels("transport_chute").observe(max(0.0, maintenant - t_det))
        elif msg.topic.endswith("/decision"):
            t_det, t_dec = lire_iso(d.get("t_detection")), lire_iso(d.get("horodatage"))
            if t_det and t_dec and "etape" in m:
                m["etape"].labels("detection_vers_decision").observe(max(0.0, t_dec - t_det))
            if d.get("ref_id") in chutes and "etape" in m:
                m["etape"].labels("reception_chute_vers_decision").observe(maintenant - chutes.pop(d["ref_id"]))

    c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_message
    c.connect_async(args.hote, args.port, keepalive=10)
    c.loop_start()

    debut, seq = time.time(), 0
    try:
        while args.duree is None or time.time() - debut < args.duree:
            if c.is_connected():
                seq += 1
                with verrou:
                    en_vol[seq] = time.perf_counter()
                c.publish(topic, json.dumps({"seq": seq}), qos=1)
            # sondes trop vieilles = perdues
            with verrou:
                trop_vieux = [s for s, t in en_vol.items() if time.perf_counter() - t > args.delai_perte]
                for s in trop_vieux:
                    en_vol.pop(s); perdus += 1
                    if "perdus" in m: m["perdus"].inc()
            if args.duree is None and seq and seq % 30 == 0 and rtts:
                print(f"[{seq}] dernier RTT {rtts[-1]*1000:.1f} ms, perdues {perdus}")
            time.sleep(args.periode)
    except KeyboardInterrupt:
        pass
    time.sleep(min(args.delai_perte, 3))
    perdus += len(en_vol)
    c.loop_stop()

    if rtts:
        r = sorted(x * 1000 for x in rtts)
        p95 = r[min(len(r) - 1, int(len(r) * 0.95))]
        print(f"\nBILAN : {seq} sondes, {len(rtts)} réponses, {perdus} perdues "
              f"({100*perdus/max(seq,1):.1f} %)")
        print(f"RTT ms : min {r[0]:.1f}  médiane {statistics.median(r):.1f}  p95 {p95:.1f}  max {r[-1]:.1f}")
        print(f"transport aller estimé (médiane/2) : {statistics.median(r)/2:.1f} ms  (budget < 500 ms)")
    else:
        print(f"\nBILAN : {seq} sondes, AUCUNE réponse")


if __name__ == "__main__":
    main()
