"""Agent P3 de surveillance MQTT et de détection d'anomalies de trafic.

Les alertes sont toujours publiées. Les ordres d'isolement sont désactivés par
défaut et ne sont émis que sur anomalie sévère avec AUTORISER_ISOLEMENT=1.
"""
import json
import os
import re
import sys
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

SKELETON_DIR = Path(os.getenv(
    "SKELETON_DIR", str(Path(__file__).resolve().parents[1] / "Agent_skeleton")
))
if str(SKELETON_DIR) not in sys.path:
    sys.path.insert(0, str(SKELETON_DIR))

from base_agent import BaseAgent

FENETRE_S = float(os.getenv("SECURITE_FENETRE_S", "10"))
SEUIL_ALERTE_MESSAGES = int(os.getenv("SECURITE_SEUIL_MESSAGES", "10"))
SEUIL_ISOLEMENT_MESSAGES = int(os.getenv("SECURITE_SEUIL_ISOLEMENT", "50"))
SEUIL_TAILLE_OCTETS = int(os.getenv("SECURITE_TAILLE_MAX_OCTETS", "4096"))
REFRACTAIRE_S = float(os.getenv("SECURITE_REFRACTAIRE_S", "30"))
MOSQUITTO_LOG_DIR = Path(os.getenv("MOSQUITTO_LOG_DIR", "/logs/mosquitto"))
SURICATA_EVE_PATH = Path(os.getenv("SURICATA_EVE_PATH", "/logs/suricata/eve.json"))
AUTORISER_ISOLEMENT = os.getenv("AUTORISER_ISOLEMENT", "0") == "1"
INVENTAIRE_PATH = Path(os.getenv(
    "INVENTAIRE_ISOLEMENT", str(Path(__file__).resolve().parents[1] / "isolement" / "inventaire.json")
))
AGENTS_FIXES = {"verif", "comm", "securite", "isolement", "supervision"}
if (FENETRE_S <= 0 or SEUIL_ALERTE_MESSAGES <= 0
        or SEUIL_ISOLEMENT_MESSAGES < SEUIL_ALERTE_MESSAGES
        or SEUIL_TAILLE_OCTETS <= 0 or REFRACTAIRE_S < 0):
    raise ValueError("configuration SECURITE_* invalide")


def topic_autorise(source, topic):
    """Vérifie la politique topic/source publiée dans CONTRAT_MQTT.md."""
    if source.startswith("vision_ch"):
        match = re.fullmatch(r"vision_ch([0-9]{2,})", source)
        if not match:
            return False
        chambre = f"chambre{match.group(1)}"
        return (topic == f"site/{chambre}/chute"
                or topic.startswith(f"agents/{source}/"))

    if source == "verif":
        return (re.fullmatch(r"site/chambre[0-9]{2,}/decision", topic) is not None
                or topic.startswith("agents/verif/"))
    if source == "comm":
        return (re.fullmatch(r"site/chambre[0-9]{2,}/annulation", topic) is not None
                or topic.startswith("agents/comm/"))
    if source == "securite":
        return (topic in ("securite/alerte", "securite/isolement")
                or topic.startswith("agents/securite/"))
    if source == "isolement":
        return topic.startswith("agents/isolement/")
    if source == "supervision":
        return (topic == "supervision/alerte_technique"
                or topic.startswith("agents/supervision/"))
    return False


class SecurityAgent(BaseAgent):
    def __init__(self):
        super().__init__("securite")
        self._lock = threading.Lock()
        self._trafic = defaultdict(deque)
        self._violations = defaultdict(deque)
        self._derniere_alerte = {}
        self._ordres_isolation_emis = set()
        self._equipements = self._charger_inventaire()
        self._threads_journaux = []

    @staticmethod
    def _charger_inventaire():
        try:
            with INVENTAIRE_PATH.open(encoding="utf-8") as f:
                return json.load(f).get("equipements", {})
        except (OSError, ValueError) as exc:
            return {}

    def setup(self):
        if not self._equipements:
            self.log.warning("inventaire P4 absent ou vide : aucun équipement ne pourra être isolé")
        self.subscribe("site/#", self._sur_message, qos=1)
        self.subscribe("agents/#", self._sur_message, qos=1)
        self._suivre_journaux()
        self.log.info(
            "surveillance MQTT active; fenêtre=%.1fs, seuil alerte=%d, seuil isolement=%d, isolement_auto=%s",
            FENETRE_S, SEUIL_ALERTE_MESSAGES, SEUIL_ISOLEMENT_MESSAGES, AUTORISER_ISOLEMENT,
        )

    def _suivre_journaux(self):
        """Suit les fichiers de sécurité montés en lecture seule dans le conteneur."""
        for nom in ("broker1.log", "broker2.log", "mosquitto.log"):
            chemin = MOSQUITTO_LOG_DIR / nom
            self._demarrer_suivi(chemin, self._sur_ligne_mosquitto)
        self._demarrer_suivi(SURICATA_EVE_PATH, self._sur_ligne_suricata)

    def _demarrer_suivi(self, chemin, callback):
        thread = threading.Thread(
            target=self._suivre_fichier, args=(chemin, callback), daemon=True,
            name=f"journal-{chemin.name}",
        )
        thread.start()
        self._threads_journaux.append(thread)

    def _suivre_fichier(self, chemin, callback):
        position = 0
        inode = None
        while True:
            try:
                with chemin.open("r", encoding="utf-8", errors="replace") as journal:
                    info = chemin.stat()
                    nouvel_inode = (info.st_dev, info.st_ino)
                    if inode is None:
                        # Ne pas republier les alertes historiques à chaque démarrage.
                        inode, position = nouvel_inode, info.st_size
                    elif inode != nouvel_inode or info.st_size < position:
                        inode, position = nouvel_inode, 0
                    journal.seek(position)
                    while True:
                        ligne = journal.readline()
                        if not ligne:
                            break
                        position = journal.tell()
                        try:
                            callback(ligne.rstrip("\\r\\n"))
                        except Exception:
                            self.log.exception("ligne invalide dans %s", chemin)
            except FileNotFoundError:
                pass
            except OSError:
                self.log.exception("lecture impossible du journal %s", chemin)
            time.sleep(1)

    def _sur_ligne_mosquitto(self, ligne):
        # Avec use_identity_as_username, l'identité TLS (CN) devient le username.
        if not re.search(r"denied.*publish|publish.*denied|not authorised.*publish", ligne, re.I):
            return
        client = re.search(r"(?:client|from)\\s+['\"]?([^ '\"]+)", ligne, re.I)
        topic = re.search(r"['\"]([^'\"]+)['\"]", ligne)
        self._publier_signal_journal("refus_acl_mosquitto", "alerte", 0.9, {
            "client": client.group(1) if client else "inconnu",
            "topic_suspect": topic.group(1) if topic else "inconnu",
            "journal": "mosquitto",
            "extrait": ligne[:500],
        })

    def _sur_ligne_suricata(self, ligne):
        try:
            evenement = json.loads(ligne)
        except (TypeError, ValueError):
            return
        if evenement.get("event_type") != "alert":
            return
        alerte = evenement.get("alert") or {}
        sid = alerte.get("signature_id", "inconnu")
        signature = alerte.get("signature", "alerte Suricata")
        severite = alerte.get("severity", 3)
        try:
            score = round(max(0.1, min(1.0, 1.0 - (int(severite) - 1) * 0.25)), 3)
        except (TypeError, ValueError):
            score = 0.5
        self._publier_signal_journal("suricata_alerte", "alerte", score, {
            "journal": "suricata", "signature_id": sid, "signature": signature,
            "ip_source": evenement.get("src_ip", "inconnu"),
            "ip_destination": evenement.get("dest_ip", "inconnu"),
            "port_destination": evenement.get("dest_port"),
            "horodatage_evenement": evenement.get("timestamp"),
        })

    def _publier_signal_journal(self, raison, niveau, score, details):
        alerte = {"equipement": details.get("client", details.get("ip_source", "inconnu")),
                  "score": score, "niveau": niveau, "raison": raison, **details}
        self.publish("securite/alerte", alerte, qos=1)
        self.log.warning("signal %s : %s", raison, details)

    def _sur_message(self, topic, data):
        maintenant = time.monotonic()
        source = data.get("source", "")
        source = source if isinstance(source, str) else ""
        source_connu = source in AGENTS_FIXES or re.fullmatch(r"vision_ch[0-9]{2,}", source)
        equipement = source if source_connu else "inconnu"
        try:
            taille = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        except (TypeError, ValueError):
            taille = SEUIL_TAILLE_OCTETS + 1

        motifs = []
        champs_communs = ("version", "id", "source", "horodatage")
        if any(champ not in data for champ in champs_communs) or data.get("version") != 1:
            motifs.append("message_contrat_invalide")
        if not source_connu:
            motifs.append("source_inconnue")
        if not source_connu or not topic_autorise(source, topic):
            motifs.append("canal_incoherent_source_topic")
        if taille > SEUIL_TAILLE_OCTETS:
            motifs.append("message_volumineux")

        with self._lock:
            if equipement:
                trafic = self._trafic[equipement]
                trafic.append(maintenant)
                while trafic and maintenant - trafic[0] > FENETRE_S:
                    trafic.popleft()
                compte_messages = len(trafic)
            else:
                compte_messages = 1

            if motifs and equipement:
                violations = self._violations[equipement]
                violations.append(maintenant)
                while violations and maintenant - violations[0] > FENETRE_S:
                    violations.popleft()
                compte_violations = len(violations)
            else:
                compte_violations = 0

        raison = motifs[0] if motifs else ""
        niveau = "alerte" if motifs else ""
        score = 0.0
        doit_isoler = False

        if motifs:
            score = min(1.0, 0.5 + 0.1 * max(0, compte_violations - 1))
        if compte_messages >= SEUIL_ALERTE_MESSAGES:
            raison = "flood_messages"
            niveau = "isolement" if compte_messages >= SEUIL_ISOLEMENT_MESSAGES else "alerte"
            score = min(1.0, compte_messages / max(1, SEUIL_ISOLEMENT_MESSAGES))
            doit_isoler = (compte_messages >= SEUIL_ISOLEMENT_MESSAGES
                           and topic_autorise(source, topic))

        if not raison:
            return
        if not equipement:
            equipement = "inconnu"

        self._publier_alerte(equipement, raison, score, niveau, topic,
                             compte_messages, compte_violations, taille, maintenant)
        if doit_isoler:
            self._demander_isolement(equipement, raison, score)

    def _publier_alerte(self, equipement, raison, score, niveau, topic,
                        compte_messages, compte_violations, taille, maintenant):
        precedente = self._derniere_alerte.get(equipement)
        escalade = precedente and precedente[1] == "alerte" and niveau == "isolement"
        if precedente and maintenant - precedente[0] < REFRACTAIRE_S and not escalade:
            return
        self._derniere_alerte[equipement] = (maintenant, niveau)
        self.publish("securite/alerte", {
            "equipement": equipement,
            "score": round(score, 3),
            "niveau": niveau,
            "raison": raison,
            "topic_suspect": topic,
            "messages_fenetre": compte_messages,
            "violations_fenetre": compte_violations,
            "taille_estimee_octets": taille,
        }, qos=1)
        self.log.warning("anomalie %s pour %s sur %s (score=%.2f)",
                         raison, equipement, topic, score)

    def _demander_isolement(self, equipement, raison, score):
        if equipement in self._ordres_isolation_emis:
            return
        fiche = self._equipements.get(equipement, {})
        ip = fiche.get("ip")
        if not ip:
            self.log.error("isolement impossible : %s absent de l'inventaire", equipement)
            return
        if not AUTORISER_ISOLEMENT:
            self._ordres_isolation_emis.add(equipement)
            self.log.error(
                "anomalie sévère pour %s; ordre non envoyé (AUTORISER_ISOLEMENT=0)", equipement
            )
            return

        ordre = {
            "action": "isoler",
            "equipement": equipement,
            "ip": ip,
            "score": round(score, 3),
            "raison": raison,
        }
        if self.client.is_connected():
            self.publish("securite/isolement", ordre, qos=1)
            self._ordres_isolation_emis.add(equipement)
            self.log.critical("ordre d'isolement publié pour %s (%s)", equipement, ip)
            return
        if self._appeler_api_isolement(ordre):
            self._ordres_isolation_emis.add(equipement)

    def _appeler_api_isolement(self, ordre):
        url = os.getenv("ISOLEMENT_API_URL")
        jeton = os.getenv("ISOLEMENT_API_TOKEN")
        if not url or not jeton:
            self.log.error("broker indisponible et API P4 non configurée; ordre non transmis")
            return
        req = Request(
            url.rstrip("/") + "/isoler",
            data=json.dumps(ordre).encode("utf-8"),
            headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=3) as reponse:
                self.log.critical("ordre d'isolement transmis à P4 par API (HTTP %s)", reponse.status)
                return 200 <= reponse.status < 300
        except (URLError, TimeoutError, OSError) as exc:
            self.log.error("échec de l'API d'isolement P4 : %s", exc)
            return False

    def get_etat(self):
        return "ok"


if __name__ == "__main__":
    SecurityAgent().run()
