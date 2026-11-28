import pandas as pd
d = pd.concat([pd.read_csv("events_lstm.csv"), pd.read_csv("events_complement.csv")])
print(d[d.extra_duree_observee < 2].groupby(["source", "label"]).size())