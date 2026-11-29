import time
import unittest
from unittest.mock import Mock

from securite.agent_securite import SecurityAgent, topic_autorise


class ModeleToujoursAnomalie:
    def predict(self, _valeurs):
        return [-1]


class AgentSecuriteMLTests(unittest.TestCase):
    def setUp(self):
        self.agent = SecurityAgent()
        self.agent._publier_alerte = Mock()
        self.agent._demander_isolement = Mock()

    def test_topic_notification_comm_est_autorise(self):
        self.assertTrue(topic_autorise("comm", "site/chambre12/notification"))

    def test_notification_comm_conforme_ne_declenche_pas_alerte(self):
        self.agent._sur_message("site/chambre12/notification", {
            "version": 1,
            "id": "notification-1",
            "source": "comm",
            "chambre": "chambre12",
            "horodatage": "2026-11-29T09:00:00Z",
        })
        self.agent._publier_alerte.assert_not_called()

    def test_artifact_isolation_forest_charge(self):
        self.agent._charger_modele()
        self.assertIsNotNone(self.agent._modele)
        self.assertEqual(
            self.agent._variables_modele,
            ["messages_par_s", "taille_moyenne", "nb_canaux", "regularite"],
        )

    def test_connexions_rapides_declenchent_alerte_et_escalade(self):
        ligne = (
            "New client connected from 10.10.20.10:1234 as vision_ch12 "
            "(p2, c1, k60, u'vision_ch12')"
        )
        for _ in range(20):
            self.agent._sur_ligne_mosquitto(ligne)

        self.assertGreaterEqual(self.agent._publier_alerte.call_count, 2)
        self.agent._demander_isolement.assert_called_once_with(
            "vision_ch12", "connexions_multiples", 1.0
        )

    def test_isolation_forest_utilise_score_a_decroissance(self):
        maintenant = time.monotonic()
        self.agent._modele = ModeleToujoursAnomalie()
        self.agent._variables_modele = ["messages_par_s", "regularite"]
        self.agent._observations["vision_ch12"].extend([
            (maintenant - 0.5, "site/chambre12/chute", 100),
            (maintenant - 0.2, "site/chambre12/chute", 100),
        ])

        for _ in range(3):
            self.agent._evaluer_modele()

        self.assertGreaterEqual(
            self.agent._scores_risque["vision_ch12"]["score"], 0.8
        )
        self.agent._demander_isolement.assert_called_once_with(
            "vision_ch12", "modele_isolation_forest", unittest.mock.ANY
        )

    def test_status_retained_n_est_pas_envoye_au_modele(self):
        maintenant = time.monotonic()
        self.agent._modele = ModeleToujoursAnomalie()
        self.agent._variables_modele = ["messages_par_s", "regularite"]
        self.agent._observations["vision_ch12"].extend([
            (maintenant - 0.5, "agents/vision_ch12/status", 100),
            (maintenant - 0.2, "agents/vision_ch12/status", 100),
        ])

        self.agent._evaluer_modele()

        self.assertEqual(self.agent._scores_risque["vision_ch12"]["score"], 0.0)
        self.agent._publier_alerte.assert_not_called()


if __name__ == "__main__":
    unittest.main()
