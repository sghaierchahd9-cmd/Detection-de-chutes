import pandas as pd
df = pd.read_csv("donnees/test_canal.csv")
v = df[(df.source == "vision_ch12") & (df.topic.str.endswith("status"))]
print(v[["t_reception", "taille_octets"]])
