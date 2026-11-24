import numpy as np, pandas as pd
from pathlib import Path
from features import CFG, load_clean, torso_points

DATA = Path(CFG["data_dir"])
md = pd.read_csv(DATA / "metadata.csv")
for vid in ["le2i_Home_01_video_(11)", "le2i_Home_01_video_(15)"]:
    r = md[md.id == vid].iloc[0]
    xy = load_clean(DATA / r.kp_file, r.width, r.height, k=3)
    _, _, L = torso_points(xy)
    s, e = int(r.fall_start), min(int(r.fall_end), len(L) - 1)
    seg = L[s:e + 1]
    print(vid, "| NaN :", np.isnan(seg).sum(),
          "| L <= 5 :", (seg <= 5).sum(), "| L min :", np.nanmin(seg))