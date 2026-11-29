"""Agent Vision : webcam/video -> MediaPipe Pose -> features -> LSTM -> MQTT."""

import os
import re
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
from event_features import event_features

class VisionAgent(BaseAgent):
    def __init__(self, model):
        configured_name = os.getenv("AGENT_NAME")
        configured_room = os.getenv("CHAMBRE")
        if configured_room is None and configured_name:
            match = re.fullmatch(r"vision_ch([0-9]{2,})", configured_name)
            if not match:
                raise ValueError("AGENT_NAME doit suivre le format vision_chNN")
            configured_room = match.group(1)
        room_number = configured_room or "12"  # chambre utilisée par le dépôt et ses ACL
        if not re.fullmatch(r"[0-9]{2,}", room_number):
            raise ValueError("CHAMBRE doit contenir au moins deux chiffres, ex. 12")
        agent_name = configured_name or f"vision_ch{room_number}"
        if agent_name != f"vision_ch{room_number}":
            raise ValueError("AGENT_NAME doit correspondre à CHAMBRE (ex. vision_ch12 / 12)")

        super().__init__(agent_name)
        self.chambre = f"chambre{room_number}"
        self.model = model
        self.threshold = float(os.getenv("THRESHOLD", str(model.threshold)))
        self.cooldown = float(os.getenv("COOLDOWN_S", "10"))   # délai de repos
        self.step = float(os.getenv("WINDOW_STEP_S", "1"))
        self.topic_alerte = f"site/{self.chambre}/chute"
        self.queue = OfflineQueue(os.getenv("QUEUE_PATH", "queue.db"))
        self._last_alert = float("-inf")
        self._flush_lock = threading.Lock()
        self.capture = None
        self.pose = None
        self.features = None
        self.subsampler = None
        self.video_source = os.getenv("VIDEO_SOURCE")
        self.video_repeat_count = int(os.getenv("VIDEO_REPEAT_COUNT", "3"))
        if self.video_repeat_count < 1:
            raise ValueError("VIDEO_REPEAT_COUNT doit etre au moins egal a 1")
        self._video_passes = 0
        self._video_file = False
        self._frame_interval = 0.0
        self.camera_index = int(os.getenv("CAMERA_INDEX", "0"))
        self.camera_fps = float(os.getenv("CAMERA_FPS", "30"))
        self.preview_path = Path(os.getenv(
            "VISION_PREVIEW_PATH", "/run/vision-preview/latest.jpg"
        ))

    def setup(self):
        source = self.video_source if self.video_source else self.camera_index
        self.capture = cv2.VideoCapture(source)
        if not self.capture.isOpened():
            raise RuntimeError(f"impossible d'ouvrir la source vidéo : {source}")

        if not self.video_source:
            camera_fourcc = os.getenv("CAMERA_FOURCC", "MJPG").upper()
            if len(camera_fourcc) == 4:
                self.capture.set(
                    cv2.CAP_PROP_FOURCC,
                    cv2.VideoWriter_fourcc(*camera_fourcc),
                )
                fourcc_value = int(self.capture.get(cv2.CAP_PROP_FOURCC))
                active_fourcc = "".join(
                    chr((fourcc_value >> (8 * index)) & 0xFF)
                    for index in range(4)
                ).strip("\x00")
                self.log.info(
                    "format camera demande=%s actif=%s",
                    camera_fourcc, active_fourcc or "inconnu",
                )
            camera_width = int(os.getenv("CAMERA_WIDTH", "320"))
            camera_height = int(os.getenv("CAMERA_HEIGHT", "240"))
            if camera_width > 0 and camera_height > 0:
                self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, camera_width)
                self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, camera_height)
                self.log.info(
                    "resolution camera demandee=%dx%d active=%dx%d",
                    camera_width, camera_height,
                    int(self.capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
                    int(self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                )

        native_fps = float(self.capture.get(cv2.CAP_PROP_FPS) or 0)
        cam_fps = native_fps if native_fps >= 15 else max(self.camera_fps, 15)
        self._video_file = bool(self.video_source and Path(self.video_source).is_file())
        source_fps = native_fps if native_fps > 0 else cam_fps
        self._frame_interval = 1.0 / source_fps if self._video_file else 0.0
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
        self.preview_path.parent.mkdir(parents=True, exist_ok=True)
        self.log.info(
            "source=%s cadre=%dx%d fps_native=%.1f fps_cible=%d",
            source, width, height, native_fps, self.features.fps,
        )
        self.log.info("device_inference=%s", self.model.device)

    # --- file hors ligne -------------------------------------------------
    def on_offline_publish(self, topic, msg, qos):
        self.queue.push(topic, msg, qos)
        self.log.warning("broker injoignable : alerte %s mise en file", msg["id"])
        return True                        # True = « je m'en occupe »

    def on_connected(self):
        # JAMAIS de code bloquant ici : on est dans le thread réseau de paho
        threading.Thread(target=self._flush_queue, daemon=True).start()

    def _publish_preview(self, frame, landmarks=None):
        preview = frame.copy()
        if landmarks is not None:
            mp.solutions.drawing_utils.draw_landmarks(
                preview, landmarks, mp.solutions.pose.POSE_CONNECTIONS
            )
        encoded, jpeg = cv2.imencode(
            ".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 75]
        )
        if not encoded:
            return
        temporary = self.preview_path.with_suffix(".tmp")
        temporary.write_bytes(jpeg.tobytes())
        os.replace(temporary, self.preview_path)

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

        frame_started = time.monotonic()
        ok, frame = self.capture.read()
        if not ok:
            if self._video_file:
                self._video_passes += 1
                if self._video_passes >= self.video_repeat_count:
                    self.log.info(
                        "fin de la vidéo après %d passage(s), arrêt de P1",
                        self._video_passes,
                    )
                    self.capture.release()
                    self._stop.set()
                elif self.capture.set(cv2.CAP_PROP_POS_FRAMES, 0):
                    self.features.reset()
                    self.subsampler.reset()
                    self.log.info(
                        "fin du passage %d/%d, reprise depuis le début",
                        self._video_passes,
                        self.video_repeat_count,
                    )
                    self._pace_video_frame(frame_started)
                else:
                    self.log.warning("impossible de revenir au début de la vidéo")
                    self.capture.release()
                    self._stop.set()
            elif self.video_source:
                self.log.warning("source vidéo terminée ou interrompue")
                self.capture.release()
                self._stop.set()
            else:
                self.log.warning("aucune nouvelle image disponible")
                time.sleep(self.step)
            return None

        if not self.subsampler.keep():
            self._pace_video_frame(frame_started)
            return None

        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self.pose.process(rgb)
        if not result.pose_landmarks:
            self._publish_preview(frame)
            self.features.update(
                np.full((33, 2), np.nan, dtype=np.float32),
                np.zeros(33, dtype=np.float32),
            )
            window = self.features.window()
            self._pace_video_frame(frame_started)
            return window

        xy = []
        vis = []
        for landmark in result.pose_landmarks.landmark:
            xy.append([landmark.x * width, landmark.y * height])
            vis.append(getattr(landmark, "visibility", 1.0))

        self.features.update(np.asarray(xy, dtype=np.float32),
                             np.asarray(vis, dtype=np.float32))
        self._publish_preview(frame, result.pose_landmarks)
        window = self.features.window()
        self._pace_video_frame(frame_started)
        return window

    def _pace_video_frame(self, frame_started):
        if self._video_file:
            remaining = self._frame_interval - (time.monotonic() - frame_started)
            if remaining > 0:
                time.sleep(remaining)

    def loop(self):
        while self.running:
            window = self.next_window()
            if window is None:
                continue

            p = self.model.predict(window)
            now = time.monotonic()
            if p >= self.threshold and now - self._last_alert >= self.cooldown:
                self._last_alert = now
                mesures = event_features(window, len(window) - 1, fps=self.features.fps)
                payload = {
                    "chambre": self.chambre,
                    "confiance": round(p, 3),
                }
                # These are the event features available at decision time. Ground
                # duration and post-fall movement require observations after this
                # window, so they are omitted instead of sending fabricated values.
                vitesse = mesures.get("vitesse_descente")
                if np.isfinite(vitesse):
                    payload["vitesse_descente"] = round(float(vitesse), 6)
                self.publish(self.topic_alerte, payload, qos=1)

    def on_stop(self):
        if self.pose is not None:
            self.pose.close()
        if self.capture is not None:
            self.capture.release()

if __name__ == "__main__":
    model_dir = Path(__file__).resolve().parent / "models"
    VisionAgent(LSTMModel(str(model_dir))).run()
