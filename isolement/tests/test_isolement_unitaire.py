"""Tests unitaires de l'agent Isolement (sans broker, sans labo).
Lancer depuis la racine du dépôt :
    python -m unittest discover -s isolement/tests -v
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, ".."))
os.environ.setdefault("SKELETON_DIR", os.path.join(ICI, "..", "..", "Agent_skeleton"))
os.environ["INVENTAIRE"] = os.path.join(ICI, "..", "inventaire.json")
os.environ["LOG_LEVEL"] = "WARNING"

from executeurs import ExecuteurDryRun  # noqa: E402
from isolement_agent import IsolementAgent  # noqa: E402


class TestIsolement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["ETAT_PATH"] = os.path.join(self.tmp, "etat.json")
        self.exe = ExecuteurDryRun()
        self.agent = IsolementAgent(executeur=self.exe)

    def ordre(self, **kw):
        base = {"version": 1, "id": "x7y8z9", "source": "securite",
                "horodatage": "2026-10-19T14:10:05Z", "score": 0.92, "raison": "flood_messages"}
        base.update(kw)
        return base

    def test_isoler_par_nom_equipement(self):
        r = self.agent.traiter(self.ordre(action="isoler", equipement="cam_ch12"))
        self.assertEqual(r["resultat"], "ok")
        self.assertEqual(r["ip"], "10.10.20.10")          # caméra analogique -> sa passerelle
        self.assertIn("10.10.20.10", self.exe.lister())

    def test_isoler_par_ip_inconnue_au_registre(self):
        r = self.agent.traiter(self.ordre(action="isoler", equipement="inconnu", ip="10.10.20.150"))
        self.assertEqual(r["resultat"], "ok")
        self.assertIn("10.10.20.150", self.exe.lister())

    def test_refus_ip_protegee(self):
        r = self.agent.traiter(self.ordre(action="isoler", equipement="x", ip="10.10.30.10"))
        self.assertEqual(r["resultat"], "refuse")
        self.assertEqual(self.exe.lister(), set())

    def test_refus_hors_reseau(self):
        r = self.agent.traiter(self.ordre(action="isoler", equipement="x", ip="8.8.8.8"))
        self.assertEqual(r["resultat"], "refuse")

    def test_refus_action_inconnue(self):
        r = self.agent.traiter(self.ordre(action="supprimer", ip="10.10.20.150"))
        self.assertEqual(r["resultat"], "refuse")

    def test_lever(self):
        self.agent.traiter(self.ordre(action="isoler", ip="10.10.20.150"))
        r = self.agent.traiter(self.ordre(action="lever", ip="10.10.20.150"))
        self.assertEqual(r["resultat"], "ok")
        self.assertEqual(self.exe.lister(), set())

    def test_etat_sauvegarde_et_resynchronisation(self):
        self.agent.traiter(self.ordre(action="isoler", ip="10.10.20.150"))
        with open(os.environ["ETAT_PATH"]) as f:
            self.assertIn("10.10.20.150", json.load(f))
        # "redémarrage du pare-feu" : la liste est vidée, l'agent la remet
        self.exe.isoles.clear()
        self.agent._resynchroniser()
        self.assertIn("10.10.20.150", self.exe.lister())

    def test_ordre_mqtt_dune_autre_source_ignore(self):
        self.agent._sur_ordre_mqtt("securite/isolement", self.ordre(action="isoler", ip="10.10.20.150", source="vision_ch12"))
        self.assertEqual(self.exe.lister(), set())

    def test_api_http(self):
        os.environ["ISOLEMENT_API_TOKEN"] = "jeton-test"
        os.environ["ISOLEMENT_API_PORT"] = "18090"
        threading.Thread(target=self.agent._api_http, daemon=True).start()
        time.sleep(0.5)

        def post(chemin, corps, jeton="jeton-test"):
            req = urllib.request.Request(f"http://127.0.0.1:18090{chemin}", data=json.dumps(corps).encode(),
                                         headers={"Authorization": f"Bearer {jeton}"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=3) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        self.assertEqual(post("/isoler", {"ip": "10.10.20.150"}, jeton="faux")[0], 401)
        code, rep = post("/isoler", {"equipement": "attaquant_labo", "ip": "10.10.20.150", "raison": "scan"})
        self.assertEqual((code, rep["resultat"]), (200, "ok"))
        self.assertEqual(post("/isoler", {"ip": "10.10.30.11"})[0], 403)
        with urllib.request.urlopen("http://127.0.0.1:18090/sante", timeout=3) as r:
            self.assertEqual(json.loads(r.read())["executeur"], "dryrun")


if __name__ == "__main__":
    unittest.main()
