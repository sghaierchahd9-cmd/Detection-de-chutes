"""Agent Isolement (P4) — « le bouton d'urgence » du réseau.

Écoute   : securite/isolement  (ordres de l'agent Sécurité de P3, contrat §4.7)
Publie   : agents/isolement/heartbeat, agents/isolement/status  (squelette P6)
           agents/isolement/resultat  (compte rendu de chaque ordre, autorisé par
           l'ACL agents/isolement/# du contrat §6)
API HTTP : secours si le broker est injoignable (contrat §4.7)
           GET  /sante            GET /isoles
           POST /isoler {"equipement": "...", "ip": "...", "raison": "..."}
           POST /lever  {"equipement": "...", "ip": "..."}
           En-tête obligatoire : Authorization: Bearer <ISOLEMENT_API_TOKEN>
"""
import ipaddress
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.getenv("SKELETON_DIR", os.path.join(os.path.dirname(__file__), "..", "Agent_skeleton")))
from base_agent import BaseAgent  # noqa: E402  (squelette commun de P6)

from executeurs import ErreurExecution, creer_executeur  # noqa: E402

TOPIC_ORDRES = "securite/isolement"
RESEAU_AUTORISE = ipaddress.ip_network(os.getenv("RESEAU_AUTORISE", "10.10.0.0/16"))


def lire_horodatage(txt):
    try:
        return datetime.strptime(txt, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


class IsolementAgent(BaseAgent):
    def __init__(self, executeur=None):
        super().__init__(os.getenv("AGENT_NAME", "isolement"))
        self.executeur = executeur or creer_executeur()
        self.inventaire = self._charger_inventaire(os.getenv("INVENTAIRE", "inventaire.json"))
        self.protegees = set(self.inventaire.get("ip_protegees", []))
        self.etat_path = os.getenv("ETAT_PATH", "etat_isolement.json")
        self.isoles = self._charger_etat()             # ip -> infos
        self._verrou = threading.Lock()
        self._derniere_erreur = None
        self.resync_s = float(os.getenv("RESYNC_S", "30"))

    # ------------------------------------------------------------ fichiers
    @staticmethod
    def _charger_inventaire(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {"equipements": {}, "ip_protegees": []}

    def _charger_etat(self):
        try:
            with open(self.etat_path, encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, ValueError):
            return {}

    def _sauver_etat(self):
        tmp = self.etat_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.isoles, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.etat_path)

    # ------------------------------------------------------------ hooks squelette
    def setup(self):
        self.subscribe(TOPIC_ORDRES, self._sur_ordre_mqtt, qos=1)
        threading.Thread(target=self._api_http, daemon=True).start()
        self.log.info("exécuteur = %s, %d équipement(s) au registre, %d IP protégée(s)",
                      self.executeur.nom, len(self.inventaire.get("equipements", {})), len(self.protegees))

    def get_etat(self):
        return "ok" if self._derniere_erreur is None else "degrade"

    def loop(self):
        # Re-synchronisation : si le pare-feu a redémarré, sa liste est vide ;
        # on ré-applique les isolements connus (opération sans effet si déjà fait).
        self._resynchroniser()
        while not self._stop.wait(self.resync_s):
            self._resynchroniser()

    def _resynchroniser(self):
        if not self.isoles:
            return
        try:
            presentes = self.executeur.lister()
            for ip, info in self.isoles.items():
                if ip not in presentes:
                    self.executeur.isoler(ip, info.get("port"), info.get("vlan"))
                    self.log.warning("isolement de %s ré-appliqué (pare-feu redémarré ?)", ip)
            self._derniere_erreur = None
        except Exception as e:
            self._derniere_erreur = str(e)
            self.log.error("re-synchronisation impossible : %s", e)

    # ------------------------------------------------------------ logique
    def _sur_ordre_mqtt(self, topic, data):
        if data.get("source") != "securite":
            self.log.warning("ordre ignoré : source %r (seul 'securite' peut ordonner)", data.get("source"))
            return
        self.traiter(data, canal="mqtt")

    def _resoudre(self, ordre):
        """Trouve IP + port de switch à partir du message (ip) ou du registre (equipement)."""
        equip = ordre.get("equipement")
        fiche = self.inventaire.get("equipements", {}).get(equip, {}) if equip else {}
        ip = ordre.get("ip") or fiche.get("ip")
        port, vlan = fiche.get("port_switch"), fiche.get("vlan")
        # L'IP du message ne correspond pas au registre : on n'agit pas sur le port
        if fiche.get("ip") and ip != fiche.get("ip"):
            port = vlan = None
        return equip, ip, port, vlan

    def traiter(self, ordre, canal="mqtt"):
        t0 = time.monotonic()
        action = ordre.get("action")
        equip, ip, port, vlan = self._resoudre(ordre)
        rapport = {"ref_id": ordre.get("id"), "action": action, "equipement": equip,
                   "ip": ip, "canal": canal}

        refus = None
        if action not in ("isoler", "lever"):
            refus = f"action inconnue : {action!r}"
        elif not ip:
            refus = f"IP introuvable pour l'équipement {equip!r}"
        else:
            try:
                adr = ipaddress.ip_address(ip)
                if adr not in RESEAU_AUTORISE:
                    refus = f"{ip} hors du réseau du site"
                elif action == "isoler" and ip in self.protegees:
                    refus = f"{ip} est protégée (infrastructure critique)"
            except ValueError:
                refus = f"IP invalide : {ip!r}"

        if refus:
            rapport.update(resultat="refuse", detail=refus)
            self.log.warning("ordre REFUSÉ : %s", refus)
        else:
            try:
                with self._verrou:
                    if action == "isoler":
                        detail = self.executeur.isoler(ip, port, vlan)
                        self.isoles[ip] = {"equipement": equip, "port": port, "vlan": vlan,
                                           "raison": ordre.get("raison"), "score": ordre.get("score"),
                                           "depuis": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
                    else:
                        info = self.isoles.get(ip, {})
                        detail = self.executeur.lever(ip, info.get("port", port), info.get("vlan", vlan))
                        self.isoles.pop(ip, None)
                    self._sauver_etat()
                self._derniere_erreur = None
                rapport.update(resultat="ok", detail=detail)
                self.log.info("%s %s (%s) : %s", action.upper(), ip, equip, detail)
            except (ErreurExecution, OSError) as e:
                self._derniere_erreur = str(e)
                rapport.update(resultat="erreur", detail=str(e))
                self.log.error("échec %s %s : %s", action, ip, e)

        rapport["duree_execution_ms"] = round((time.monotonic() - t0) * 1000, 1)
        t_ordre = lire_horodatage(ordre.get("horodatage"))
        if t_ordre:   # délai ordre -> isolement (à ajouter au délai attaque -> ordre de P3)
            rapport["delai_depuis_ordre_s"] = round((datetime.now(timezone.utc) - t_ordre).total_seconds(), 1)
        if self.client.is_connected():
            self.publish(f"agents/{self.name}/resultat", rapport, qos=1)
        return rapport

    # ------------------------------------------------------------ API HTTP
    def _api_http(self):
        agent = self
        jeton = os.getenv("ISOLEMENT_API_TOKEN", "")
        if not jeton:
            self.log.warning("ISOLEMENT_API_TOKEN vide : API HTTP désactivée")
            return

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                agent.log.debug("http " + fmt, *args)

            def _repondre(self, code, obj):
                corps = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def _autorise(self):
                return self.headers.get("Authorization") == f"Bearer {jeton}"

            def do_GET(self):
                if self.path == "/sante":
                    return self._repondre(200, {"etat": agent.get_etat(), "executeur": agent.executeur.nom,
                                                "broker_connecte": agent.client.is_connected()})
                if not self._autorise():
                    return self._repondre(401, {"erreur": "jeton invalide"})
                if self.path == "/isoles":
                    return self._repondre(200, agent.isoles)
                self._repondre(404, {"erreur": "inconnu"})

            def do_POST(self):
                if not self._autorise():
                    return self._repondre(401, {"erreur": "jeton invalide"})
                if self.path not in ("/isoler", "/lever"):
                    return self._repondre(404, {"erreur": "inconnu"})
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    ordre = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return self._repondre(400, {"erreur": "JSON invalide"})
                ordre["action"] = self.path.strip("/")
                rapport = agent.traiter(ordre, canal="http")
                code = {"ok": 200, "refuse": 403}.get(rapport["resultat"], 500)
                self._repondre(code, rapport)

        port = int(os.getenv("ISOLEMENT_API_PORT", "8090"))
        ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    IsolementAgent().run()
