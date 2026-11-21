import numpy as np

kp = np.load("fall_keypoints/keypoints/le2i_Coffee_room_01_video_6.npy")
print(kp.shape, kp.dtype)      # (157, 33, 4) float32
print(kp[0])                   # les 33 points de la 1re image
print(kp[0, 0])                # le point 0 (nez) de la 1re image