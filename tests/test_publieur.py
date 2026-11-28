import paho.mqtt.client as mqtt

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.connect("localhost", 1883)
client.loop_start()
info = client.publish("test/python", "bonjour depuis Python", qos=1)
info.wait_for_publish()
client.loop_stop()
client.disconnect()