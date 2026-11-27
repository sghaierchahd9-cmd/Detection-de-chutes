"""Agent de vérification des chutes (P7 / agent « verif »).

Flux :
chute (vision_ch12) -> règles provisoires par variable
    - règles non satisfaites -> alerte_rejetee (immédiat)
    - règles satisfaites     -> fenêtre d'attente (threading.Timer)
          * un soignant annule pendant la fenêtre -> alerte_rejetee (motif annulee_soignant)
          * fenêtre écoulée sans annulation       -> alerte_confirmee

Les règles ci-dessous sont PROVISOIRES : elles seront remplacées par le
modèle ML entraîné sur le dataset
(confiance, duree_sol_s, vitesse_descente, mouvement_apres_chute, heure, label).
"""
import os
import sys
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import joblib
import pandas as pd

# --- import du squelette (dossier frère : ../Agent_skeleton/base_agent.py) ---
SKELETON_DIR = os.getenv(
    "AGENT_SKELETON_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Agent_skeleton"),
)
sys.path.insert(0, os.path.abspath(SKELETON_DIR))

from base_agent import BaseAgent

# ------------------------------------------------------------------ topics
# À confirmer avec le contrat  (préfixes éventuels).
TOPIC_CHUTE = os.getenv("TOPIC_CHUTE", "chute")
TOPIC_ANNULATION = os.getenv("TOPIC_ANNULATION", "annulation")
TOPIC_CONFIRMEE = os.getenv("TOPIC_CONFIRMEE", "alerte_confirmee")
TOPIC_REJETEE = os.getenv("TOPIC_REJETEE", "alerte_rejetee")

# ----------------------------------------------------- règles provisoires
SEUIL_CONFIANCE = 0.8          # confiance de la vision : obligatoire
SEUIL_CONFIANCE_NUIT = 0.7     # plus tolérant la nuit (chute plus grave, moins de témoins)
SEUIL_DUREE_SOL_S = 3.0        # au sol depuis au moins 3 s
SEUIL_VITESSE_DESCENTE = 1.0   # descente rapide (vraie chute, pas s'asseoir/s'allonger)
SEUIL_MOUVEMENT_MAX = 0.2      # peu de mouvement après la chute (ne se relève pas)
MIN_CRITERES_SECONDAIRES = 2   # sur 3 : durée, vitesse, mouvement
NUIT_DEBUT, NUIT_FIN = 22, 6   # nuit = 22h -> 6h

DELAI_ATTENTE_S = float(os.getenv("DELAI_ATTENTE_S", "30"))  # fenêtre d'annulation
TZ = ZoneInfo(os.getenv("TZ_LOCAL", "Africa/Tunis"))

FEATURES = ["confiance", "duree_sol_s", "vitesse_descente",
            "mouvement_apres_chute", "heure"]
MODEL_PATH = os.getenv("MODEL_PATH", "filtre.joblib")
SEUIL_PROBA = float(os.getenv("SEUIL_PROBA", "0.35"))  # à baisser pour favoriser le rappel

try:
    MODEL = joblib.load(MODEL_PATH)
except FileNotFoundError:
    MODEL = None  # pas de modèle : on retombe sur les règles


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


def evaluer_regles_provisoires(data: dict):
    """Retourne (plausible: bool, details: dict) selon les règles provisoires."""
    confiance = float(data.get("confiance", 0))
    duree = float(data.get("duree_sol_s", 0))
    vitesse = float(data.get("vitesse_descente", 0))
    mouvement = float(data.get("mouvement_apres_chute", 1))
    heure = extraire_heure(data)

    seuil_conf = SEUIL_CONFIANCE_NUIT if est_nuit(heure) else SEUIL_CONFIANCE

    ok_confiance = confiance > seuil_conf
    criteres = {
        "duree_sol": duree >= SEUIL_DUREE_SOL_S,
        "vitesse_descente": vitesse >= SEUIL_VITESSE_DESCENTE,
        "mouvement_apres_chute": mouvement <= SEUIL_MOUVEMENT_MAX,
    }
    nb_ok = sum(criteres.values())
    plausible = ok_confiance and nb_ok >= MIN_CRITERES_SECONDAIRES

    details = {
        "confiance": confiance,
        "duree_sol_s": duree,
        "vitesse_descente": vitesse,
        "mouvement_apres_chute": mouvement,
        "heure": heure,
        "nuit": est_nuit(heure),
        "seuil_confiance": seuil_conf,
        "criteres": criteres,
    }
    return plausible, details

def evaluer_regles(data: dict):
    """Retourne (plausible: bool, details: dict)."""
    heure = extraire_heure(data)
    ligne = {
        "confiance": float(data.get("confiance", 0)),
        "duree_sol_s": float(data.get("duree_sol_s", 0)),
        "vitesse_descente": float(data.get("vitesse_descente", 0)),
        "mouvement_apres_chute": float(data.get("mouvement_apres_chute", 1)),
        "heure": heure,
    }

    if MODEL is None:
        return evaluer_regles_provisoires(ligne)  # ancienne logique

    X = pd.DataFrame([[ligne[f] for f in FEATURES]], columns=FEATURES)
    classes = list(MODEL.classes_)
    proba = float(MODEL.predict_proba(X)[0][classes.index(1)])  # 1 = vraie chute
    plausible = proba >= SEUIL_PROBA

    details = {**ligne, "proba_chute": round(proba, 3), "methode": "random_forest"}
    return plausible, details

class VerifAgent(BaseAgent):
    def setup(self):
        self._lock = threading.Lock()
        # chute_id -> {"timer": Timer, "chambre": str, "details": dict}
        self._en_attente = {}
        # chute_id -> "confirmee" | "rejetee" | "annulee" (historique léger)
        self._historique = {}
        self._compteurs = {"recues": 0, "confirmees": 0, "rejetees": 0, "annulees": 0}

        self.subscribe(TOPIC_CHUTE, self.on_chute)
        self.subscribe(TOPIC_ANNULATION, self.on_annulation)

    # ------------------------------------------------------------- chute
    def on_chute(self, topic, data):
        chute_id = data.get("id")
        if not chute_id:
            self.log.warning("chute sans id, ignorée")
            return
        chambre = data.get("chambre", "inconnue")

        try:
            plausible, details = evaluer_regles(data)
        except (TypeError, ValueError):
            self.log.warning("chute %s : champs invalides, rejetée", chute_id)
            self._rejeter(chute_id, chambre, {}, motif="donnees_invalides")
            return

        with self._lock:
            self._compteurs["recues"] += 1
            if chute_id in self._en_attente or chute_id in self._historique:
                self.log.info("chute %s déjà traitée, doublon ignoré", chute_id)
                return

        if not plausible:
            self.log.info("chute %s (%s) rejetée par les règles : %s",
                        chute_id, chambre, details["criteres"])
            self._rejeter(chute_id, chambre, details, motif="regles_non_satisfaites")
            return

        # Plausible -> fenêtre d'attente pendant laquelle un soignant peut annuler
        timer = threading.Timer(
            DELAI_ATTENTE_S, self._confirmer, args=(chute_id, chambre, details)
        )
        timer.daemon = True
        with self._lock:
            self._en_attente[chute_id] = {
                "timer": timer, "chambre": chambre, "details": details,
            }
        timer.start()
        self.log.info("chute %s (%s) plausible : confirmation dans %.0f s sauf annulation",
                    chute_id, chambre, DELAI_ATTENTE_S)

    # -------------------------------------------------------- annulation
    def on_annulation(self, topic, data):
        """Annulation par un soignant : par ref_id (prioritaire) ou par chambre."""
        ref_id = data.get("ref_id")
        chambre = data.get("chambre")
        soignant = data.get("source", "inconnu")

        with self._lock:
            cibles = []
            if ref_id:
                if ref_id in self._en_attente:
                    cibles.append(ref_id)
            elif chambre:
                cibles = [i for i, e in self._en_attente.items() if e["chambre"] == chambre]

            entrees = [(i, self._en_attente.pop(i)) for i in cibles]

        if not entrees:
            self.log.info("annulation reçue (ref_id=%s, chambre=%s) : aucune alerte en attente "
                        "(déjà confirmée, rejetée ou inconnue)", ref_id, chambre)
            return

        for chute_id, entree in entrees:
            entree["timer"].cancel()
            self.log.info("chute %s annulée par %s", chute_id, soignant)
            with self._lock:
                self._historique[chute_id] = "annulee"
                self._compteurs["annulees"] += 1
            self.publish(TOPIC_REJETEE, {
                "ref_id": chute_id,
                "chambre": entree["chambre"],
                "motif": "annulee_soignant",
                "annule_par": soignant,
            })

    # ------------------------------------------------------ résultats
    def _confirmer(self, chute_id, chambre, details):
        """Appelé par le Timer si personne n'a annulé."""
        with self._lock:
            if self._en_attente.pop(chute_id, None) is None:
                return  # annulée entre-temps
            self._historique[chute_id] = "confirmee"
            self._compteurs["confirmees"] += 1
        self.log.warning("ALERTE CONFIRMÉE : chute %s (%s)", chute_id, chambre)
        self.publish(TOPIC_CONFIRMEE, {
            "ref_id": chute_id,
            "chambre": chambre,
            "confiance": details["confiance"],
            "duree_sol_s": details["duree_sol_s"],
            "vitesse_descente": details["vitesse_descente"],
            "mouvement_apres_chute": details["mouvement_apres_chute"],
            "delai_attente_s": DELAI_ATTENTE_S,
        })

    def _rejeter(self, chute_id, chambre, details, motif):
        with self._lock:
            self._historique[chute_id] = "rejetee"
            self._compteurs["rejetees"] += 1
        self.publish(TOPIC_REJETEE, {
            "ref_id": chute_id,
            "chambre": chambre,
            "motif": motif,
            "confiance": details.get("confiance"),
            "criteres": details.get("criteres"),
        })

    # ------------------------------------------------ heartbeat / arrêt
    def get_etat(self) -> str:
        return "ok"

    def on_stop(self):
        with self._lock:
            for entree in self._en_attente.values():
                entree["timer"].cancel()
            if self._en_attente:
                self.log.warning("arrêt avec %d alerte(s) en attente non confirmée(s)",
                                len(self._en_attente))
            self._en_attente.clear()


if __name__ == "__main__":
    VerifAgent().run()