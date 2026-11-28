import os
import paho.mqtt.client as mqtt

def on_connect(client, userdata, flags, reason_code, properties):
    print("Connecté, code :", reason_code)
    client.subscribe("test/#")

def on_message(client, userdata, msg):
    print(msg.topic, "->", msg.payload.decode())

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect = on_connect
client.on_message = on_message
client.tls_set(ca_certs=os.getenv("TLS_CA", "../certs/ca.crt"),
               certfile=os.getenv("TLS_CERT", "../certs/securite.crt"),
               keyfile=os.getenv("TLS_KEY", "../certs/securite.key"))
client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883")))
client.loop_forever()
