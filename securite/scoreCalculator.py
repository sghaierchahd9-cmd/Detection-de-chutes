import joblib
import pandas as pd

objet = joblib.load("modele/isolation_forest.joblib")
modele, variables = objet["modele"], objet["variables"]

normal = pd.read_csv("donnees/variables_normal.csv").dropna(subset=variables)
normal = normal.assign(score=modele.decision_function(normal[variables].to_numpy()))
print(normal.sort_values("score").head(5)[["source", "fenetre"] + variables + ["score"]])