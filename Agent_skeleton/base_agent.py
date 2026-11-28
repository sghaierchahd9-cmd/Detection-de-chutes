import os
from Agent_skeleton.base_agent import BaseAgent

os.environ.setdefault("AGENT_NAME", "test_squelette")
os.environ.setdefault("MQTT_HOST", "localhost")
os.environ.setdefault("MQTT_PORT", "1883")

class AgentTest(BaseAgent):
    def on_connected(self):
        self.log.info("on_connected() appelé")

    def loop(self):
        while not self._stop.wait(2):
            self.log.info("toujours vivant, etat=%s", self.get_etat())

if __name__ == "__main__":
    AgentTest().run()