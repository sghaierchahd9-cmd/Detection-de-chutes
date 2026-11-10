
import json
from importlib import import_module
import logging
import os
import re
import signal
import threading
import uuid
from datetime import datetime, timezone

try:
    mqtt = import_module("paho.mqtt.client")
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        "Missing MQTT dependency; install it with: python -m pip install paho-mqtt"
    ) from exc

CONTRACT_VERSION = 1
NAME_RE = re.compile(r"^[a-z0-9_]+$")  # minuscules, chiffres, tiret bas (contrat §2)


def now_iso() -> str:
    """Horodatage ISO 8601 UTC"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    """Identifiant court et unique de message."""
    return uuid.uuid4().hex[:8]


class BaseAgent:
    def __init__(self, name=None):
        self.name = name or os.getenv("AGENT_NAME")
        if not self.name or not NAME_RE.match(self.name):
            raise ValueError(
                "AGENT_NAME invalide : minuscules/chiffres/_ uniquement "
                "(ex. vision_ch12, verif, securite, isolement, comm, supervision)"
            )

        # --- config par variables d'environnement ---
        self.host = os.getenv("MQTT_HOST", "localhost")
        self.port = int(os.getenv("MQTT_PORT", "8883"))  # 1883 désactivé (contrat §7)
        self.hb_every = float(os.getenv("HEARTBEAT_INTERVAL", "5"))  # contrat §4.4

        # --- topics imposés par le contrat §3 ---
        self.hb_topic = f"agents/{self.name}/heartbeat"
        self.status_topic = f"agents/{self.name}/status"

        self._subs = []  # (topic, qos, callback)
        self._stop = threading.Event()

        logging.basicConfig(
            level=os.getenv("LOG_LEVEL", "INFO"),
            format="%(asctime)s %(levelname)s [" + self.name + "] %(message)s",
        )
        self.log = logging.getLogger(self.name)

        # --- client MQTT : client_id = nom de l'agent (= CN du certificat) ---
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=self.name
        )

        # mTLS : l'identité MQTT est le CN du certificat, pas de mot de passe
        ca, crt, key = (os.getenv(k) for k in ("TLS_CA", "TLS_CERT", "TLS_KEY"))
        if ca:
            self.client.tls_set(ca_certs=ca, certfile=crt or None, keyfile=key or None)
        else:
            self.log.warning("TLS_CA absent : connexion NON chiffrée (dev uniquement)")

        # Last Will (contrat §4.5) : publié par le broker si l'agent disparaît
        self.client.will_set(
            self.status_topic,
            json.dumps(self._status_payload("hors_ligne")),
            qos=1,
            retain=True,
        )
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.on_subscribe = self._on_subscribe

    # ------------------------------------------------------------------ hooks
    def setup(self):
        pass

    def on_connected(self):
        pass

    def on_offline_publish(self, topic, msg, qos) -> bool:
        return False  # False = on laisse paho garder le message en mémoire

    def get_etat(self) -> str:
        return "ok"

    def loop(self):
        while not self._stop.wait(1):
            pass

    def on_stop(self):
        pass

    # ------------------------------------------------------------ API publique
    @property
    def running(self) -> bool:
        return not self._stop.is_set()

    def subscribe(self, topic, callback, qos=1):
        """callback(topic: str, data: dict). Réabonnement auto après reconnexion."""
        self._subs.append((topic, qos, callback))
        if self.client.is_connected():
            self.client.subscribe(topic, qos)

    def publish(self, topic, payload: dict, qos=1, retain=False) -> str:
        """Complète les champs obligatoires du contrat (version, id, source,
        horodatage) et publie. Retourne l'id du message (utile pour ref_id).
        Un message rejoué (file SQLite) garde son id et son horodatage d'origine."""
        msg = dict(payload)
        msg.setdefault("version", CONTRACT_VERSION)
        msg.setdefault("id", new_id())
        msg["source"] = self.name  # doit toujours être égal au CN du certificat
        msg.setdefault("horodatage", now_iso())

        if qos >= 1 and not self.client.is_connected():
            if self.on_offline_publish(topic, msg, qos):
                return msg["id"]

        info = self.client.publish(
            topic, json.dumps(msg, ensure_ascii=False), qos=qos, retain=retain
        )
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            self.log.warning("publish %s : rc=%s", topic, info.rc)
        return msg["id"]

    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())  # docker stop
        self.setup()
        self.client.connect_async(self.host, self.port)
        self.client.loop_start()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        try:
            self.loop()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self):
        self._stop.set()
        try:
            self.on_stop()
        except Exception:
            self.log.exception("erreur dans on_stop")
        # Une déconnexion PROPRE ne déclenche pas le Last Will : on publie
        # nous-mêmes hors_ligne, sinon P7 croirait l'agent encore en ligne.
        if self.client.is_connected():
            info = self.client.publish(
                self.status_topic,
                json.dumps(self._status_payload("hors_ligne")),
                qos=1,
                retain=True,
            )
            info.wait_for_publish(timeout=2)
        self.client.disconnect()
        self.client.loop_stop()

    # --------------------------------------------------------------- internes
    def _status_payload(self, etat):
        return {
            "version": CONTRACT_VERSION,
            "id": new_id(),
            "source": self.name,
            "horodatage": now_iso(),
            "etat": etat,
        }

    def _on_connect(self, client, userdata, flags, rc, props=None):
        if rc.is_failure:
            self.log.error("connexion refusée par le broker : %s", rc)
            return
        self.log.info("connecté à %s:%s", self.host, self.port)
        client.publish(
            self.status_topic,
            json.dumps(self._status_payload("en_ligne")),
            qos=1,
            retain=True,
        )
        for topic, qos, _ in self._subs:  # ré-abonnement après reconnexion
            client.subscribe(topic, qos)
        try:
            self.on_connected()
        except Exception:
            self.log.exception("erreur dans on_connected")

    def _on_disconnect(self, client, userdata, flags, rc, props=None):
        self.log.warning("déconnecté (%s), reconnexion automatique", rc)

    def _on_subscribe(self, client, userdata, mid, rc_list, props=None):
        # Un refus d'ACL apparaît ici (code 0x80) : très utile pour tester avec P7
        if any(getattr(rc, "is_failure", False) for rc in rc_list):
            self.log.error("abonnement REFUSÉ (ACL ?) : %s", rc_list)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except (ValueError, UnicodeDecodeError):
            self.log.warning("JSON invalide sur %s, ignoré", msg.topic)
            return
        if not isinstance(data, dict):
            return
        for topic, _, cb in self._subs:
            if mqtt.topic_matches_sub(topic, msg.topic):
                try:
                    cb(msg.topic, data)
                except Exception:
                    self.log.exception("erreur dans le handler de %s", msg.topic)

    def _heartbeat_loop(self):
        while not self._stop.wait(self.hb_every):
            try:
                etat = self.get_etat()
            except Exception:
                etat = "degrade"
            if self.client.is_connected():
                self.publish(self.hb_topic, {"etat": etat}, qos=0)