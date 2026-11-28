"""Agent de vérification des chutes (P2), compatible avec le contrat MQTT v1.0.

Le filtre actif reste une règle provisoire tant qu'un jeu de données réel,
groupé par vidéo, ne permet pas d'entraîner et d'évaluer un modèle fiable.
"""
import os
import sys
import threading
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import joblib
import numpy as np

SKELETON_DIR = os.getenv(
    "AGENT_SKELETON_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Agent_skeleton"),
)
sys.path.insert(0, os.path.abspath(SKELETON_DIR))

from base_agent import BaseAgent

# ----------------------------------------------------- règle provisoire
TOPIC_CHUTE = "site/+/chute"
TOPIC_ANNULATION = "site/+/annulation"
SEUIL_CONFIANCE = 0.8
SEUIL_CONFIANCE_NUIT = 0.7
NUIT_DEBUT, NUIT_FIN = 22, 6   # nuit = 22h -> 6h
TZ = ZoneInfo(os.getenv("TZ_LOCAL", "Africa/Tunis"))
MODEL_PATH = Path(os.getenv(
    "MODEL_PATH", str(Path(__file__).resolve().with_name("filtre.joblib"))
)).expanduser()
try:
    MODEL_BUNDLE = joblib.load(MODEL_PATH)
except FileNotFoundError:
    MODEL_BUNDLE = None
if MODEL_BUNDLE is not None and not all(
    key in MODEL_BUNDLE for key in ("model", "seuil", "features")
):
    raise ValueError(f"Artefact ML invalide : {MODEL_PATH}")


def est_nuit(heure: int) -> bool:
    return heure >= NUIT_DEBUT or heure < NUIT_FIN


def extraire_heure(data: dict) -> int:
    """Heure locale (0-23) : champ 'heure' s'il existe, sinon dérivée de 'horodatage'."""
    if "heure" in data:
        try:
            return int(data["heure"]) % 24
        except (TypeError, ValueError):
            pass
    try:
        dt = datetime.strptime(data["horodatage"], "%Y-%m-%dT%H:%M:%SZ")
        return dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ).hour
    except (KeyError, ValueError, TypeError):
        return datetime.now(TZ).hour


def evaluer_regles(data: dict):
    """Utilise un modèle compatible si les données requises sont présentes, sinon la règle transitoire."""
    heure = extraire_heure(data)
    confiance = float(data.get("confiance", 0))
    if not np.isfinite(confiance) or not 0 <= confiance <= 1:
        raise ValueError("confiance doit être comprise entre 0 et 1")

    if MODEL_BUNDLE is not None:
        valeurs = {
            "confiance": confiance,
            "duree_sol_s": data.get("duree_sol_s"),
            "vitesse_descente": data.get("vitesse_descente"),
            "mouvement_apres_chute": data.get("mouvement_apres_chute"),
            "heure": heure,
        }
        if MODEL_BUNDLE.get("heure_cyclique"):
            valeurs["heure_sin"] = float(np.sin(2 * np.pi * heure / 24))
            valeurs["heure_cos"] = float(np.cos(2 * np.pi * heure / 24))
        features = MODEL_BUNDLE["features"]
        manquantes = [nom for nom in features if valeurs.get(nom) is None]
        if not manquantes:
            X = np.asarray([[float(valeurs[nom]) for nom in features]], dtype=float)
            modele = MODEL_BUNDLE["model"]
            classe_1 = list(modele.classes_).index(1)
            proba = float(modele.predict_proba(X)[0][classe_1])
            return proba >= float(MODEL_BUNDLE["seuil"]), {
                "confiance": confiance,
                "methode": MODEL_BUNDLE.get("nom", "modele_ml"),
                "proba_chute": proba,
            }
    else:
        manquantes = []

    seuil = SEUIL_CONFIANCE_NUIT if est_nuit(heure) else SEUIL_CONFIANCE
    plausible = confiance >= seuil
    details = {
        "confiance": confiance,
        "heure": heure,
        "nuit": est_nuit(heure),
        "seuil_confiance": seuil,
        "methode": "regle_provisoire_confiance",
    }
    if MODEL_BUNDLE is not None:
        details["champs_modele_absents"] = manquantes
    return plausible, details

class VerifAgent(BaseAgent):
    def setup(self):
        self._lock = threading.Lock()
        # chute_id -> état; borné pour éviter une croissance mémoire permanente.
        self._historique = OrderedDict()
        self._compteurs = {"recues": 0, "confirmees": 0, "rejetees": 0, "annulees": 0}

        if MODEL_BUNDLE is None:
            self.log.warning("aucun modèle ML chargé : filtre provisoire confiance actif")
        else:
            self.log.info("artefact ML chargé : %s", MODEL_PATH)

        self.subscribe(TOPIC_CHUTE, self.on_chute)
        self.subscribe(TOPIC_ANNULATION, self.on_annulation)

    # ------------------------------------------------------------- chute
    def on_chute(self, topic, data):
        chute_id = data.get("id")
        parts = topic.split("/")
        chambre = data.get("chambre")
        if (len(parts) != 3 or parts[0] != "site" or parts[2] != "chute"
                or not chambre or parts[1] != chambre):
            self.log.warning("message chute/topic incohérent sur %s, ignoré", topic)
            return
        if not chute_id or data.get("version") != 1 or not data.get("horodatage"):
            self.log.warning("message chute incomplet sur %s, ignoré", topic)
            return

        with self._lock:
            if chute_id in self._historique:
                self.log.info("chute %s déjà traitée, doublon ignoré", chute_id)
                return
            self._historique[chute_id] = {"decision": "en_traitement", "chambre": chambre}
            self._compteurs["recues"] += 1

        try:
            plausible, details = evaluer_regles(data)
        except (TypeError, ValueError, OverflowError):
            self.log.warning("chute %s : confiance invalide, rejetée", chute_id)
            self._publier_decision(chute_id, chambre, data, "alerte_rejetee",
                                   motif="donnees_invalides")
            return

        if details.get("champs_modele_absents"):
            self.log.warning("modèle ignoré pour %s : champs absents %s",
                             chute_id, details["champs_modele_absents"])

        if not plausible:
            self.log.info("chute %s (%s) rejetée par la règle provisoire", chute_id, chambre)
            self._publier_decision(chute_id, chambre, data, "alerte_rejetee",
                                   motif="seuil_confiance")
            return

        self.log.info("chute %s (%s) confirmée par la règle provisoire", chute_id, chambre)
        self._publier_decision(chute_id, chambre, data, "alerte_confirmee")

    # -------------------------------------------------------- annulation
    def on_annulation(self, topic, data):
        """Enregistre l'annulation d'une décision; ne republie pas de décision."""
        ref_id = data.get("ref_id")
        parts = topic.split("/")
        chambre = data.get("chambre")
        if (len(parts) != 3 or parts[0] != "site" or parts[2] != "annulation"
                or not ref_id or not chambre or parts[1] != chambre):
            self.log.warning("annulation/topic incomplet ou incohérent sur %s, ignoré", topic)
            return
        with self._lock:
            etat = self._historique.get(ref_id)
            if (not etat or etat["decision"] != "alerte_confirmee"
                    or etat["chambre"] != chambre):
                self.log.info("annulation %s sans décision confirmée connue, ignorée", ref_id)
                return
            etat["decision"] = "annulee"
            self._compteurs["annulees"] += 1
        self.log.info("décision de chute %s annulée (référence conservée)", ref_id)

    # ------------------------------------------------------ résultats
    def _publier_decision(self, chute_id, chambre, source, decision, motif=None):
        """Publie l'unique décision associée à une alerte Vision."""
        payload = {
            "ref_id": chute_id,
            "chambre": chambre,
            "decision": decision,
            "t_detection": source["horodatage"],
        }
        if motif:
            payload["motif"] = motif
        with self._lock:
            self._historique[chute_id] = {"decision": decision, "chambre": chambre}
            self._historique.move_to_end(chute_id)
            while len(self._historique) > 10000:
                self._historique.popitem(last=False)
            self._compteurs["confirmees" if decision == "alerte_confirmee" else "rejetees"] += 1
        self.publish(f"site/{chambre}/decision", payload, qos=1)

    # ------------------------------------------------ heartbeat / arrêt
    def get_etat(self) -> str:
        return "ok"

    def on_stop(self):
        with self._lock:
            self._historique.clear()


if __name__ == "__main__":
    VerifAgent("verif").run()
