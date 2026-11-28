import pandas as pd
df = pd.read_csv("donnees/test_connexions.csv")
v = df[(df.source == "vision_ch12") & (df.topic.str.endswith("status"))]
print(len(v), "status pour vision_ch12")