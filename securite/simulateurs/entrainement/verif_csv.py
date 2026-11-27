import sys
import pandas as pd

df = pd.read_csv(sys.argv[1])
vivant = df[df.retained == 0]
duree = vivant.t_reception.max() - vivant.t_reception.min()

print("Messages :", len(df), "dont retained :", int(df.retained.sum()))
print("Durée (s) :", round(duree))
print("Messages/s :", round(len(vivant) / duree, 2))
print(vivant.groupby("source").size())
print(vivant.groupby("topic").size().sort_values().tail(5))