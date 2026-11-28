import joblib
import pandas as pd

objet = joblib.load("modele/isolation_forest.joblib")
modele, variables = objet["modele"], objet["variables"]

normal = pd.read_csv("donnees/variables_normal.csv").dropna(subset=variables)
scores = modele.decision_function(normal[variables].to_numpy())

print("Nombre de fenêtres normales :", len(normal))
print("Scores : min", scores.min(), "/ 5e percentile", 
      pd.Series(scores).quantile(0.05), "/ médiane", pd.Series(scores).median())