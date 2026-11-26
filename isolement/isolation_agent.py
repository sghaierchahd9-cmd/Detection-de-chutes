import os
import ssl
import json
import time
import uuid
import subprocess
import threading
from datetime import datetime, timezone
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import paho.mqtt.client as mqtt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(BASE_DIR, "isolate.sh")

AGENT_NAME = os.getenv("MQTT_CLIENT_ID", "isolement")
MQTT_BROKER = os.getenv("MQTT_BROKER", "10.10.30.10")
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
CA_CERT = os.getenv("CA_CERT", "/certs/ca.crt")
CLIENT_CERT = os.getenv("CLIENT_CERT", "/certs/isolement.crt")
CLIENT_KEY = os.getenv("CLIENT_KEY", "/certs/isolement.key")
API_PORT = int(os.getenv("API_PORT", "8000"))
HEARTBEAT_INTERVAL = int(os.getenv("HEARTBEAT_INTERVAL", "5"))

EQUIPEMENTS = {
    "10.10.20.10": {"port": "eth1", "vlan": "20"},  # Passerelle edge
    "10.10.30.10": {"port": "eth2", "vlan": "30"},  # Serveurs
    "10.10.40.10": {"port": "eth3", "vlan": "40"},  # PC Admin
}

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def short_id() -> str:
    return uuid.uuid4().hex[:6]

def build_meta() -> dict:
    return {
        "version": 1,
        "id": short_id(),
        "source": AGENT_NAME,
        "horodatage": utc_now(),
    }

def executer_isolement(action: str, ip: str):
    if action not in ["isoler", "lever"]:
        raise ValueError(f"Action invalide: {action}")
    if ip not in EQUIPEMENTS:
        raise ValueError(f"IP inconnue: {ip}")

    port = EQUIPEMENTS[ip]["port"]
    vlan = EQUIPEMENTS[ip]["vlan"]
    subprocess.run([SCRIPT_PATH, action, port, vlan, ip], check=True)

app = FastAPI(title="API Isolement P4")

class OrdreIsolement(BaseModel):
    action: str
    ip: str
    equipement: str = ""
    raison: str = ""

@app.post("/isolement")
def api_isolement(ordre: OrdreIsolement):
    try:
        executer_isolement(ordre.action, ordre.ip)
        return {"status": "ok", "action": ordre.action, "ip": ordre.ip}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

def on_connect(client, userdata, flags, rc):
    if rc == 0:
        client.subscribe("securite/isolement", qos=1)
        status_payload = {**build_meta(), "etat": "en_ligne"}
        client.publish(f"agents/{AGENT_NAME}/status", json.dumps(status_payload), qos=1, retain=True)
        print(f"[MQTT] Connecté au broker {MQTT_BROKER}:{MQTT_PORT}")
    else:
        print(f"[MQTT] Échec de connexion (code {rc})")

def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        action = payload.get("action")
        ip = payload.get("ip")
        if action and ip:
            executer_isolement(action, ip)
    except Exception as e:
        print(f"[ERREUR MQTT] {e}")

def boucle_heartbeat(client: mqtt.Client):
    while True:
        time.sleep(HEARTBEAT_INTERVAL)
        if client.is_connected():
            hb = {**build_meta(), "etat": "ok"}
            client.publish(f"agents/{AGENT_NAME}/heartbeat", json.dumps(hb), qos=0)

def demarrer_mqtt():
    client = mqtt.Client(client_id=AGENT_NAME)

    # Last Will (Contrat §4.5)
    lwt_payload = {**build_meta(), "etat": "hors_ligne"}
    client.will_set(f"agents/{AGENT_NAME}/status", json.dumps(lwt_payload), qos=1, retain=True)

    # Configuration mTLS (Contrat §6 & §7)
    if os.path.exists(CA_CERT) and os.path.exists(CLIENT_CERT) and os.path.exists(CLIENT_KEY):
        client.tls_set(
            ca_certs=CA_CERT,
            certfile=CLIENT_CERT,
            keyfile=CLIENT_KEY,
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
        )
    else:
        print("[MQTT] Certificats mTLS introuvables — tentative sans TLS (mode dev uniquement).")

    client.on_connect = on_connect
    client.on_message = on_message

    threading.Thread(target=boucle_heartbeat, args=(client,), daemon=True).start()

    while True:
        try:
            client.connect(MQTT_BROKER, MQTT_PORT, 60)
            client.loop_forever()
        except Exception as e:
            print(f"[MQTT] Broker non joignable ({e}). Nouvelle tentative dans 5s (API HTTP active sur :{API_PORT}).")
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=demarrer_mqtt, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=API_PORT)