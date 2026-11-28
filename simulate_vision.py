"""
Simulateur temporaire d'un agent Vision pour tester P7 / supervision.

À lancer depuis la racine du projet :
    python simulate_vision.py

Commandes disponibles dans le terminal :
    pause   : arrête uniquement les heartbeats, sans couper MQTT
    resume  : reprend les heartbeats
    status  : affiche l'état d'envoi des heartbeats
    quit    : arrête proprement le simulateur

Pour tester le timeout de 15 secondes, utiliser "pause".
La connexion MQTT reste ouverte : aucun Last Will ne doit être publié.
"""

import os
import threading
from pathlib import Path

from Agent_skeleton.base_agent import BaseAgent


PROJECT_ROOT = Path(__file__).resolve().parent
ENV_FILE = PROJECT_ROOT / "config" / "common.env"


def load_env_file(path: Path) -> None:
    """Charge simplement les variables KEY=VALUE sans écraser l'environnement."""
    if not path.exists():
        raise FileNotFoundError(f"Fichier de configuration introuvable : {path}")

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key and key not in os.environ:
            os.environ[key] = value

    # Résout les chemins relatifs des certificats depuis la racine du projet.
    # Le simulateur doit utiliser l'identité/certificat de vision_ch12,
    # et non le certificat supervision utilisé par l'agent P7.
    ca_path = PROJECT_ROOT / "certs" / "ca.crt"
    vision_cert = PROJECT_ROOT / "certs" / "vision_ch12.crt"
    vision_key = PROJECT_ROOT / "certs" / "vision_ch12.key"

    if ca_path.exists():
        os.environ["TLS_CA"] = str(ca_path)
    if vision_cert.exists():
        os.environ["TLS_CERT"] = str(vision_cert)
    if vision_key.exists():
        os.environ["TLS_KEY"] = str(vision_key)

    # Si les certificats sont rangés ailleurs, les chemins de common.env
    # restent utilisables, à condition qu'ils correspondent à vision_ch12.
    for variable in ("TLS_CA", "TLS_CERT", "TLS_KEY"):
        value = os.getenv(variable)
        if value and not Path(value).is_absolute():
            candidate = PROJECT_ROOT / value
            if candidate.exists():
                os.environ[variable] = str(candidate)


class VisionSimulator(BaseAgent):
    def __init__(self):
        super().__init__(name="vision_ch12")
        self._send_heartbeats = threading.Event()
        self._send_heartbeats.set()

    def _heartbeat_loop(self):
        """Même fréquence que BaseAgent, mais contrôlable avec pause/resume."""
        while not self._stop.wait(self.hb_every):
            if not self._send_heartbeats.is_set():
                continue

            if self.client.is_connected():
                self.publish(
                    self.hb_topic,
                    {"etat": "ok", "simulation": True},
                    qos=0,
                )

    def loop(self):
        self.log.info("Simulateur prêt. Attente de la connexion MQTT.")
        self.log.info("Commandes : pause | resume | status | quit")

        while self.running:
            try:
                command = input("vision_ch12> ").strip().lower()
            except EOFError:
                self.log.info("Fin de l'entrée standard : arrêt propre.")
                break

            if command == "pause":
                self._send_heartbeats.clear()
                self.log.warning(
                    "Heartbeats en pause ; connexion MQTT maintenue. "
                    "Attends au moins 16 secondes pour tester le timeout."
                )
            elif command == "resume":
                self._send_heartbeats.set()
                self.log.info("Heartbeats repris.")
            elif command == "status":
                state = "ACTIFS" if self._send_heartbeats.is_set() else "EN PAUSE"
                self.log.info(
                    "Heartbeats %s ; MQTT connecté=%s",
                    state,
                    self.client.is_connected(),
                )
            elif command in ("quit", "exit"):
                self.log.info("Arrêt demandé.")
                break
            elif command:
                self.log.info("Commande inconnue. Utilise pause, resume, status ou quit.")


if __name__ == "__main__":
    load_env_file(ENV_FILE)

    required = ("MQTT_HOST", "TLS_CA", "TLS_CERT", "TLS_KEY")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise SystemExit(
            "Variables manquantes dans config/common.env : " + ", ".join(missing)
        )

    for variable in ("TLS_CA", "TLS_CERT", "TLS_KEY"):
        cert_path = Path(os.environ[variable])
        if not cert_path.is_file():
            raise SystemExit(
                f"{variable} pointe vers un fichier introuvable : {cert_path}"
            )

    print("Agent simulé : vision_ch12")
    print(f"Broker MQTT : {os.getenv('MQTT_HOST')}:{os.getenv('MQTT_PORT', '8883')}")
    print("Certificat client : vérifié (chemin présent)")
    VisionSimulator().run()
