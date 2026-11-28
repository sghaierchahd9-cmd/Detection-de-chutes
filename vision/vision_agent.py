"""Agent Vision : webcam/video -> MediaPipe Pose -> features -> LSTM -> MQTT."""

import os
import sys
import threading
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

SKELETON_DIR = Path(__file__).resolve().parents[1] / "Agent_skeleton"
if str(SKELETON_DIR) not in sys.path:
    sys.path.insert(0, str(SKELETON_DIR))

from base_agent import BaseAgent
from features import StreamingFeatures, FrameSubsampler
from lstm_model import LSTMModel
from sqlite_queue import OfflineQueue

class VisionAgent(BaseAgent):
    def __init__(self, model):
        super().__init__()                # AGENT_NAME vient de l'environnement
        self.model = model
        self.threshold = float(os.getenv("THRESHOLD", str(model.threshold)))
        self.cooldown = float(os.getenv("COOLDOWN_S", "10"))   # délai de repos
        self.step = float(os.getenv("WINDOW_STEP_S", "1"))
        self.topic_alerte = os.getenv("TOPIC_ALERTE", "alertes/chute")  # À CONFIRMER
        self.queue = OfflineQueue(os.getenv("QUEUE_PATH", "queue.db"))
        self._last_alert = float("-inf")
        self._flush_lock = threading.Lock()
        self.capture = None
        self.pose = None
        self.features = None
        self.subsampler = None
        self.video_source = os.getenv("VIDEO_SOURCE")
        self.camera_index = int(os.getenv("CAMERA_INDEX", "0"))
        self.camera_fps = float(os.getenv("CAMERA_FPS", "30"))

    def setup(self):
        source = self.video_source if self.video_source else self.camera_index
        self.capture = cv2.VideoCapture(source)
        if not self.capture.isOpened():
            raise RuntimeError(f"impossible d'ouvrir la source vidéo : {source}")

        native_fps = float(self.capture.get(cv2.CAP_PROP_FPS) or 0)
        cam_fps = native_fps if native_fps >= 15 else max(self.camera_fps, 15)
        width = int(self.capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise RuntimeError("dimensions vidéo invalides")

        self.subsampler = FrameSubsampler(cam_fps)
        self.features = StreamingFeatures(height)
        self.pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            smooth_landmarks=True,
            min_detection_confidence=float(os.getenv("POSE_DETECTION_CONF", "0.5")),
            min_tracking_confidence=float(os.getenv("POSE_TRACKING_CONF", "0.5")),
        )
        self.log.info(
            "source=%s cadre=%dx%d fps_native=%.1f fps_cible=%d",
            source, width, height, native_fps, self.features.fps,
        )

    # --- file hors ligne -------------------------------------------------
    def on_offline_publish(self, topic, msg, qos):
        self.queue.push(topic, msg, qos)
        self.log.warning("broker injoignable : alerte %s mise en file", msg["id"])
        return True                        # True = « je m'en occupe »

    def on_connected(self):
        # JAMAIS de code bloquant ici : on est dans le thread réseau de paho
        threading.Thread(target=self._flush_queue, daemon=True).start()

    def _flush_queue(self):
        if not self._flush_lock.acquire(blocking=False):
            return                         # un renvoi est déjà en cours
        try:
            while self.running and self.client.is_connected():
                rows = self.queue.peek()
                if not rows:
                    return
                for seq, topic, payload, qos in rows:
                    info = self.client.publish(topic, payload, qos=qos)
                    info.wait_for_publish(timeout=5)     # attend le PUBACK
                    if not info.is_published():
                        return             # on garde la ligne, on réessaiera
                    self.queue.delete(seq) # supprimé SEULEMENT après l'accusé
                    self.log.info("alerte rejouée (seq=%s)", seq)
        finally:
            self._flush_lock.release()

    # --- détection ---------------------------------------------------------
    def next_window(self):
        if self.capture is None or not self.capture.isOpened():
            return None

        ok, frame = self.capture.read()
        if not ok:
            if self.video_source:
                self.log.info("fin de la source vidéo")
                self.capture.release()
            else:
                self.log.warning("aucune nouvelle image disponible")
                time.sleep(self.step)
            return None

        if not self.subsampler.keep():
            return None

        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self.pose.process(rgb)
        if not result.pose_landmarks:
            self.features.update(
                np.full((33, 2), np.nan, dtype=np.float32),
                np.zeros(33, dtype=np.float32),
            )
            return self.features.window()

        xy = []
        vis = []
        for landmark in result.pose_landmarks.landmark:
            xy.append([landmark.x * width, landmark.y * height])
            vis.append(getattr(landmark, "visibility", 1.0))

        self.features.update(np.asarray(xy, dtype=np.float32),
                             np.asarray(vis, dtype=np.float32))
        return self.features.window()

    def loop(self):
        while self.running:
            window = self.next_window()
            if window is None:
                continue

            p = self.model.predict(window)
            now = time.monotonic()
            if p >= self.threshold and now - self._last_alert >= self.cooldown:
                self._last_alert = now
                self.publish(self.topic_alerte,
                             {"type": "chute_suspectee", "confiance": round(p, 3)},
                             qos=1)

    def on_stop(self):
        if self.pose is not None:
            self.pose.close()
        if self.capture is not None:
            self.capture.release()

if __name__ == "__main__":
    model_dir = Path(__file__).resolve().parent / "models"
    VisionAgent(LSTMModel(str(model_dir))).run()