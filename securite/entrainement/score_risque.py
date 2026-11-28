"""Score de risque avec décroissance, par équipement (tâche 7).

Principe (guide, page 12) : un compteur par équipement qui monte à chaque
anomalie détectée et redescend tout seul avec le temps, comme une
température. Deux seuils : le premier déclenche une alerte (contrat §4.6,
niveau "alerte"), le second déclenche l'isolement (niveau "isolement",
puis §4.7 action "isoler").

Pourquoi une décroissance et pas juste "anomalie détectée -> isolement" :
le guide insiste (page 12, "à retenir" de P4/P3) sur le fait qu'une seule
petite anomalie ne doit pas isoler un équipement sain à tort. La
décroissance absorbe les anomalies isolées (un faux positif de
l'Isolation Forest, par exemple) tout en laissant le score grimper vite si
les anomalies se répètent, ce qui est la signature d'une vraie attaque
(flood, canal interdit) plutôt que d'un bruit ponctuel.

Ce module est réutilisé tel quel par l'Agent Sécurité (tâche 8) : il reçoit
les fenêtres au fil de l'eau en production, les méthodes `ScoreRisque.*`
restent les mêmes qu'en traitement par lot ici.
"""
import argparse

import joblib
import pandas as pd


class ScoreRisque:
    """Maintient un score de risque par équipement, avec décroissance au temps.

    Le score est un nombre entre 0 et 1. Chaque pas de temps (une fenêtre de
    10 s) où l'équipement est jugé anormal, le score monte de `hausse`.
    Chaque pas de temps, qu'il soit anormal ou non, le score redescend
    ensuite de `decroissance_par_fenetre` (jamais sous 0). Cette
    décroissance s'applique MÊME pendant une fenêtre anormale : le score
    est donc la résultante des deux effets, pas juste une accumulation.
    """

    def __init__(self, hausse=0.3, demi_vie_s=60, taille_fenetre_s=10,
                 seuil_alerte=0.5, seuil_isolement=0.8):
        self.hausse = hausse
        self.demi_vie_s = demi_vie_s
        self.taille_fenetre_s = taille_fenetre_s
        self.seuil_alerte = seuil_alerte
        self.seuil_isolement = seuil_isolement
        self._scores = {}
        self._dernier_t = {}  # équipement -> dernier t_debut_fenetre vu

    def mettre_a_jour(self, equipement, est_anomalie, t_fenetre):
        """Avance le score en tenant compte du temps RÉEL écoulé depuis la
        dernière observation de cet équipement (et non d'un pas fixe),
        pour rester correct même si deux fenêtres consécutives dans les
        données viennent de moments très différents."""
        score = self._scores.get(equipement, 0.0)
        dernier_t = self._dernier_t.get(equipement)
        if dernier_t is not None:
            ecoule = max(0.0, t_fenetre - dernier_t)
            score *= 0.5 ** (ecoule / self.demi_vie_s)

        if est_anomalie:
            score = min(1.0, score + self.hausse)

        self._scores[equipement] = score
        self._dernier_t[equipement] = t_fenetre

        if score >= self.seuil_isolement:
            return "isolement", score
        if score >= self.seuil_alerte:
            return "alerte", score
        return "normal", score

    def score_actuel(self, equipement):
        return self._scores.get(equipement, 0.0)


def rejouer(df, modele, variables, score_risque):
    resultats = []
    for _, ligne in df.sort_values(["source", "t_debut_fenetre"]).iterrows():
        if pd.isna(ligne[variables]).any():
            est_anomalie = False
        else:
            X = ligne[variables].to_numpy().reshape(1, -1)
            est_anomalie = modele.predict(X)[0] == -1
        niveau, score = score_risque.mettre_a_jour(
            ligne.source, est_anomalie, ligne.t_debut_fenetre)
        resultats.append({
            "source": ligne.source, "fenetre": ligne.fenetre,
            "t_debut_fenetre": ligne.t_debut_fenetre,
            "label": ligne.get("label", "?"),
            "anomalie_modele": est_anomalie,
            "score": round(score, 3), "niveau": niveau,
        })
    return pd.DataFrame(resultats)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--variables", required=True,
                   help="CSV de variables (normal + attaques mélangés, triés "
                        "par source puis fenetre)")
    p.add_argument("--modele", default="modele/isolation_forest.joblib")
    p.add_argument("--hausse", type=float, default=0.3)
    p.add_argument("--demi-vie-s", type=float, default=60)
    p.add_argument("--seuil-alerte", type=float, default=0.5)
    p.add_argument("--seuil-isolement", type=float, default=0.8)
    p.add_argument("--sortie", default="donnees/score_risque.csv")
    args = p.parse_args()

    objet = joblib.load(args.modele)
    modele, variables = objet["modele"], objet["variables"]

    df = pd.read_csv(args.variables)
    score_risque = ScoreRisque(hausse=args.hausse, demi_vie_s=args.demi_vie_s,
                               seuil_alerte=args.seuil_alerte,
                               seuil_isolement=args.seuil_isolement)
    resultats = rejouer(df, modele, variables, score_risque)
    resultats.to_csv(args.sortie, index=False)

    print(f"{len(resultats)} lignes écrites dans {args.sortie}\n")

    # --- Par équipement : score maximum atteint et niveau le plus haut, par label ---
    resume = (resultats.groupby(["source", "label"])
              .agg(score_max=("score", "max"),
                   niveau_max=("niveau", lambda s: s.map(
                       {"normal": 0, "alerte": 1, "isolement": 2}).max()))
              .reset_index())
    resume["niveau_max"] = resume.niveau_max.map(
        {0: "normal", 1: "alerte", 2: "isolement"})
    print(resume.to_string(index=False))

    # --- Faux positifs au niveau "isolement" : équipements sains isolés à tort ---
    isolements_normaux = resultats[(resultats.label == "normal") &
                                   (resultats.niveau == "isolement")]
    print(f"\nFenêtres normales ayant atteint 'isolement' à tort : "
          f"{len(isolements_normaux)} / "
          f"{len(resultats[resultats.label == 'normal'])}")


if __name__ == "__main__":
    main()