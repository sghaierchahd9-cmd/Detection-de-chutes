from dotenv import load_dotenv
load_dotenv("config/common.env")
load_dotenv("config/securite.env", override=True)

"""Agent Sécurité (P3), construit sur le squelette commun de P6 (BaseAgent).

Reprend : fenêtre glissante de 10 s par équipement (tâche 5), modèle
Isolation Forest (tâche 6), score de risque avec décroissance (tâche 7).
La connexion MQTT, la reconnexion, le heartbeat et le Last Will viennent
tous du squelette de P6 : ce fichier ne s'occupe que de ce qui est propre
à P3.

Variables d'environnement (voir Agent_skeleton/base_agent.py pour celles
du squelette : AGENT_NAME, MQTT_HOST, MQTT_PORT, TLS_CA, TLS_CERT, TLS_KEY,
HEARTBEAT_INTERVAL, LOG_LEVEL) :
  MODEL_PATH            chemin du modèle joblib (entrainer_modele.py)
  EVE_JSON_PATH         chemin du eve.json de P4 (vide = non surveillé)
  ISOLEMENT_API_URL     secours si le broker est injoignable (contrat §4.7)
  SEUIL_ALERTE, SEUIL_ISOLEMENT, DEMI_VIE_S, HAUSSE
"""
import json
import os
import threading
import time

import joblib
import numpy as np

from Agent_skeleton.base_agent import BaseAgent

try:
    import requests
except ImportError:
    requests = None  # le secours API isolement devient alors indisponible

MODEL_PATH = os.getenv("MODEL_PATH", "modele/isolation_forest.joblib")
EVE_JSON_PATH = os.getenv("EVE_JSON_PATH", "")
ISOLEMENT_API_URL = os.getenv("ISOLEMENT_API_URL", "")

TAILLE_FENETRE_S = 10.0

# Adresse fixe de la passerelle edge (dossier d'architecture v2, point 1 du
# journal de modifications) : tous les agents vision_chNN y sont hébergés,
# donc c'est elle qu'on isole, quel que soit le vision_chNN visé.
IP_PASSERELLE = "10.10.20.10"


class ScoreRisque:
    """Reprise telle quelle de entrainement/score_risque.py (tâche 7).

    Décroissance basée sur le temps réel écoulé depuis la dernière
    observation de l'équipement, pour rester correcte même si l'agent a
    été silencieux un moment (panne réseau, redémarrage).
    """

    def __init__(self, hausse, demi_vie_s, seuil_alerte, seuil_isolement):
        self.hausse = hausse
        self.demi_vie_s = demi_vie_s
        self.seuil_alerte = seuil_alerte
        self.seuil_isolement = seuil_isolement
        self._scores = {}
        self._dernier_t = {}

    def mettre_a_jour(self, equipement, est_anomalie, t):
        score = self._scores.get(equipement, 0.0)
        dernier_t = self._dernier_t.get(equipement)
        if dernier_t is not None:
            ecoule = max(0.0, t - dernier_t)
            score *= 0.5 ** (ecoule / self.demi_vie_s)
        if est_anomalie:
            score = min(1.0, score + self.hausse)
        self._scores[equipement] = score
        self._dernier_t[equipement] = t
        if score >= self.seuil_isolement:
            return "isolement", score
        if score >= self.seuil_alerte:
            return "alerte", score
        return "normal", score


class FenetreGlissante:
    """Accumule les messages des 10 dernières secondes, par équipement.

    Même principe que entrainement/extraire_variables.py (tâche 5), mais
    EN DIRECT : un verrou protège l'accès, car les messages arrivent
    depuis le thread réseau du squelette pendant que la boucle principale
    lit les variables.

    Limite d'adaptation au squelette : BaseAgent ne transmet aux callbacks
    que le JSON déjà décodé (topic, dict), pas la taille d'origine en
    octets. `taille_octets` est donc approximée en ré-encodant le dict,
    ce qui peut différer de quelques octets du message réellement reçu
    (ordre des clés, échappement unicode). Négligeable pour la variable
    `taille_moyenne`, mais à noter si des écarts fins sont recherchés.
    """

    def __init__(self):
        self._messages = {}
        self._verrou = threading.Lock()

    def ajouter(self, equipement, t, topic, donnees):
        taille = len(json.dumps(donnees, ensure_ascii=False).encode("utf-8"))
        with self._verrou:
            self._messages.setdefault(equipement, []).append((t, topic, taille))

    def variables(self, equipement, t_maintenant):
        with self._verrou:
            msgs = self._messages.get(equipement, [])
            msgs = [m for m in msgs if t_maintenant - m[0] <= TAILLE_FENETRE_S]
            self._messages[equipement] = msgs

        if not msgs:
            return None
        instants = np.array(sorted(m[0] for m in msgs))
        intervalles = np.diff(instants)
        regularite = float(np.std(intervalles)) if len(intervalles) >= 1 else np.nan
        return {
            "messages_par_s": len(msgs) / TAILLE_FENETRE_S,
            "taille_moyenne": float(np.mean([m[2] for m in msgs])),
            "nb_canaux": len({m[1] for m in msgs}),
            "regularite": regularite,
        }

    def equipements_actifs(self):
        with self._verrou:
            return list(self._messages.keys())


class SurveillantEveJson:
    """Suit un fichier eve.json comme `tail -f` et avertit à chaque nouvelle
    ligne (une alerte Suricata). Format attendu : un objet JSON par ligne,
    avec au moins "src_ip" (voir attaques/attaque_scan_nmap.py pour un
    exemple simulé, en attendant le vrai fichier de P4)."""

    def __init__(self, chemin, sur_alerte, log):
        self.chemin = chemin
        self.sur_alerte = sur_alerte
        self.log = log

    def demarrer(self):
        if not self.chemin:
            self.log.info("EVE_JSON_PATH non configuré : Suricata non surveillé.")
            return
        threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        while not os.path.exists(self.chemin):
            time.sleep(2)
        with open(self.chemin, "r", encoding="utf-8") as f:
            f.seek(0, os.SEEK_END)  # ignore ce qui existait avant le démarrage
            while True:
                ligne = f.readline()
                if not ligne:
                    time.sleep(0.5)
                    continue
                try:
                    self.sur_alerte(json.loads(ligne))
                except json.JSONDecodeError:
                    pass  # ligne incomplète ou corrompue : ignorée


class AgentSecurite(BaseAgent):
    """Implémente les hooks de BaseAgent : setup, on_connected, loop, get_etat."""

    def setup(self):
        objet = joblib.load(MODEL_PATH)
        self.modele = objet["modele"]
        self.variables_modele = objet["variables"]
        self.log.info("Modèle chargé, variables : %s", self.variables_modele)

        self.score_risque = ScoreRisque(
            hausse=float(os.getenv("HAUSSE", "0.3")),
            demi_vie_s=float(os.getenv("DEMI_VIE_S", "60")),
            seuil_alerte=float(os.getenv("SEUIL_ALERTE", "0.5")),
            seuil_isolement=float(os.getenv("SEUIL_ISOLEMENT", "0.8")),
        )
        self.fenetre = FenetreGlissante()
        self.equipements_isoles = set()
        self._dernier_etat = "ok"

        self.suricata = SurveillantEveJson(EVE_JSON_PATH, self._sur_alerte_suricata,
                                          self.log)
        self.suricata.demarrer()

    def on_connected(self):
        # Droits de lecture de securite d'après le contrat §6.
        self.subscribe("site/#", self._sur_message, qos=1)
        self.subscribe("agents/#", self._sur_message, qos=1)

    def get_etat(self):
        return self._dernier_etat

    # --- Réception des messages ----------------------------------------------
    def _sur_message(self, topic, donnees):
        source = donnees.get("source", "inconnu")
        if source == self.name:
            return  # ignore ses propres heartbeats/status
        self.fenetre.ajouter(source, time.time(), topic, donnees)

    # --- Publication, via self.publish du squelette (remplit version/id/
    #     source/horodatage automatiquement, contrat §1) -----------------------
    def _publier_alerte(self, equipement, score, niveau, raison):
        self.publish("securite/alerte",
                     {"equipement": equipement, "score": round(score, 3),
                      "niveau": niveau, "raison": raison}, qos=1)

    def _publier_isolement(self, equipement, score, raison, action="isoler"):
        if equipement in self.equipements_isoles and action == "isoler":
            return  # déjà demandé, pas la peine de republier en boucle
        payload = {"action": action, "equipement": equipement, "ip": IP_PASSERELLE,
                  "score": round(score, 3), "raison": raison}
        self.publish("securite/isolement", payload, qos=1)
        if action == "isoler":
            self.equipements_isoles.add(equipement)
        else:
            self.equipements_isoles.discard(equipement)
        self._appeler_secours_si_hors_ligne(payload)

    def _appeler_secours_si_hors_ligne(self, payload):
        """Secours prévu par le contrat §4.7 : si le broker est injoignable,
        appeler directement l'API de P4, plutôt que de compter sur une
        publication MQTT qui ne partira pas."""
        if self.client.is_connected() or not ISOLEMENT_API_URL or not requests:
            return
        try:
            requests.post(ISOLEMENT_API_URL, json=payload, timeout=3)
        except requests.RequestException as e:
            self.log.warning("Échec du secours API isolement : %s", e)

    # --- Suricata --------------------------------------------------------------
    def _sur_alerte_suricata(self, evenement):
        """Format de P4 encore à confirmer (voir README, Questions ouvertes) :
        on suppose ici src_ip + alert.signature, à ajuster à réception du
        vrai eve.json."""
        if evenement.get("src_ip", "") != IP_PASSERELLE:
            return  # évènement sur un autre équipement, pas le nôtre à traiter
        signature = evenement.get("alert", {}).get("signature", "").lower()
        raison = "scan_ports" if "scan" in signature else "flood_messages"
        niveau, score = self.score_risque.mettre_a_jour(
            "vision_passerelle", True, time.time())
        self._publier_alerte("vision_passerelle", score, niveau, raison)
        if niveau == "isolement":
            self._publier_isolement("vision_passerelle", score, raison)

    # --- Boucle principale : évalue chaque équipement toutes les 10 s -----------
    def loop(self):
        while not self._stop.wait(TAILLE_FENETRE_S):
            t = time.time()
            degrade = False
            for equipement in self.fenetre.equipements_actifs():
                variables = self.fenetre.variables(equipement, t)
                if variables is None:
                    continue
                valeurs = [variables.get(v) for v in self.variables_modele]
                if any(v is None or (isinstance(v, float) and np.isnan(v))
                      for v in valeurs):
                    est_anomalie = False  # pas assez de messages pour juger
                else:
                    est_anomalie = self.modele.predict([valeurs])[0] == -1

                niveau, score = self.score_risque.mettre_a_jour(
                    equipement, est_anomalie, t)

                if niveau in ("alerte", "isolement"):
                    raison = ("flood_messages" if variables["messages_par_s"] > 1
                              else "canal_interdit")
                    self._publier_alerte(equipement, score, niveau, raison)
                    degrade = True
                if niveau == "isolement":
                    self._publier_isolement(equipement, score, raison)
                elif equipement in self.equipements_isoles and niveau == "normal":
                    self._publier_isolement(equipement, score, "retour_normal",
                                           action="lever")
            self._dernier_etat = "degrade" if degrade else "ok"

    def on_stop(self):
        self.log.info("Arrêt de l'Agent Sécurité.")


if __name__ == "__main__":
    AgentSecurite().run()