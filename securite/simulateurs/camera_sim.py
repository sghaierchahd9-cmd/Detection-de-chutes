import json, os, time, uuid
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

AGENT = "vision_ch12"
HOST = os.getenv("MQTT_HOST", "localhost")
PORT = int(os.getenv("MQTT_PORT", "8883"))

def maintenant():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def message(**champs):
    return json.dumps({"version": 1, "id": uuid.uuid4().hex[:6],
                       "source": AGENT, "horodatage": maintenant(), **champs})

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=AGENT)
client.tls_set(ca_certs=os.getenv("TLS_CA", "/certs/ca.crt"),
                certfile=os.getenv("TLS_CERT", f"/certs/{AGENT}.crt"),
                keyfile=os.getenv("TLS_KEY", f"/certs/{AGENT}.key"))
client.will_set(f"agents/{AGENT}/status", message(etat="hors_ligne"), qos=1, retain=True)
client.connect(HOST, PORT)
client.loop_start()
client.publish(f"agents/{AGENT}/status", message(etat="en_ligne"), qos=1, retain=True)

try:
    while True:
        client.publish(f"agents/{AGENT}/heartbeat", message(etat="ok"), qos=0)
        print("heartbeat envoyé")
        time.sleep(5)
except KeyboardInterrupt:
    client.loop_stop()
    client.disconnect()
