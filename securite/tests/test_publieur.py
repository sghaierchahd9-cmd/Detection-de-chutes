import os
import paho.mqtt.client as mqtt

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.tls_set(ca_certs=os.getenv("TLS_CA", "../certs/ca.crt"),
               certfile=os.getenv("TLS_CERT", "../certs/securite.crt"),
               keyfile=os.getenv("TLS_KEY", "../certs/securite.key"))
client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883")))
client.loop_start()
info = client.publish("test/python", "bonjour depuis Python", qos=1)
info.wait_for_publish()
client.loop_stop()
client.disconnect()
