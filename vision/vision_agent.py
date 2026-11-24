#redefinition de  l'agent selon squelette de base_agent.py



import os, random, threading, time
from base_agent import BaseAgent
from sqlite_queue import OfflineQueue

class FakeModel:
    """Même interface que le vrai : predict(fenetre) -> confiance dans [0,1]."""
    def predict(self, window):
        return random.random() ** 20      # rarement > 0.5 (~3 % des fenêtres)

class VisionAgent(BaseAgent):
    def __init__(self, model):
        super().__init__()                # AGENT_NAME vient de l'environnement
        self.model = model
        self.threshold = float(os.getenv("THRESHOLD", "0.5"))
        self.cooldown = float(os.getenv("COOLDOWN_S", "10"))   # délai de repos
        self.step = float(os.getenv("WINDOW_STEP_S", "1"))
        self.topic_alerte = os.getenv("TOPIC_ALERTE", "alertes/chute")  # À CONFIRMER
        self.queue = OfflineQueue(os.getenv("QUEUE_PATH", "queue.db"))
        self._last_alert = float("-inf")
        self._flush_lock = threading.Lock()

    # --- file hors ligne -------------------------------------------------
    def on_offline_publish(self, topic, msg, qos):
        self.queue.push(topic, msg, qos)
        self.log.warning("broker injoignable : alerte %s mise en file", msg["id"])
        return True                        # True = « je m'en occupe »

    def on_connected(self):
        # JAMAIS de code bloquant ici : on est dans le thread réseau de paho
        threading.Thread(target=self._flush_queue, daemon=True).start()

    def _flush_queue(self):
        if not self._flush_lock.acquire(blocking=False):
            return                         # un renvoi est déjà en cours
        try:
            while self.running and self.client.is_connected():
                rows = self.queue.peek()
                if not rows:
                    return
                for seq, topic, payload, qos in rows:
                    info = self.client.publish(topic, payload, qos=qos)
                    info.wait_for_publish(timeout=5)     # attend le PUBACK
                    if not info.is_published():
                        return             # on garde la ligne, on réessaiera
                    self.queue.delete(seq) # supprimé SEULEMENT après l'accusé
                    self.log.info("alerte rejouée (seq=%s)", seq)
        finally:
            self._flush_lock.release()

    # --- détection ---------------------------------------------------------
    def next_window(self):
        # TODO : remplacer par vidéo -> pose -> features.py -> fenêtre (30, F)
        return None

    def loop(self):
        while self.running:
            p = self.model.predict(self.next_window())
            now = time.monotonic()
            if p >= self.threshold and now - self._last_alert >= self.cooldown:
                self._last_alert = now
                self.publish(self.topic_alerte,
                             {"type": "chute_suspectee", "confiance": round(p, 3)},
                             qos=1)
            self._stop.wait(self.step)     # attente interrompable par docker stop

if __name__ == "__main__":
    VisionAgent(FakeModel()).run()