import pandas as pd
md = pd.read_csv("fall_keypoints/metadata.csv")
print(md[["id", "dataset", "kp_file", "width", "height", "fps", "n_frames"]].head(10))