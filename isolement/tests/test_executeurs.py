"""Tests des cas d'échec et d'idempotence de l'exécuteur nftables."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from executeurs import ErreurExecution, ExecuteurNftables  # noqa: E402


class FauxLanceur:
    def __init__(self, reponses):
        self.reponses = iter(reponses)
        self.appels = []

    def run(self, cible, commande):
        self.appels.append((cible, commande))
        return next(self.reponses)


class TestLeverNftables(unittest.TestCase):
    def test_set_absent_ne_signale_pas_une_liberation_reussie(self):
        lanceur = FauxLanceur([
            (1, "Error: No such file or directory"),
            (1, "Error: No such file or directory"),
        ])
        executeur = ExecuteurNftables(lanceur)

        with self.assertRaisesRegex(ErreurExecution, "set quarantaine absent"):
            executeur.lever("10.10.20.10")

    def test_element_deja_absent_est_idempotent_si_le_set_existe(self):
        lanceur = FauxLanceur([
            (1, "Error: No such file or directory"),
            (0, '{"nftables":[{"set":{"elem":[]}}]}'),
        ])
        executeur = ExecuteurNftables(lanceur)

        resultat = executeur.lever("10.10.20.10")

        self.assertIn("retirée de la quarantaine", resultat)
        self.assertEqual(len(lanceur.appels), 2)


if __name__ == "__main__":
    unittest.main()
