"""
lstm_model.py : le modèle + son wrapper d'inférence.
Importé à la fois par train.py (entraînement) et par vision_agent.py (production),
pour qu'il n'y ait qu'UNE définition du réseau (même logique que features.py).
"""
import json
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from data_utils import Standardizer
from features import ALL_FEATURES, N_FEATURES


class LSTMDetector(nn.Module):
    def __init__(self, f, h=32):
        super().__init__()
        self.lstm = nn.LSTM(f, h, batch_first=True)
        self.fc = nn.Linear(h, 1)

    def forward(self, x):                       # x : (B, T, F) -> logits (B,)
        _, (hn, _) = self.lstm(x)
        return self.fc(hn[-1]).squeeze(-1)


class LSTMModel:
    """Prédit la confiance dans [0, 1] à partir d'une fenêtre brute (30, 7)."""

    def __init__(self, model_dir="models"):
        d = Path(model_dir)
        self.cfg = json.loads((d / "lstm_vision.json").read_text(encoding="utf-8"))
        if self.cfg["features"] != ALL_FEATURES:
            raise ValueError(
                   f"Modèle entraîné avec {self.cfg['features']}, "
                   f"features.py fournit {ALL_FEATURES} : réentraîner ou corriger.")
        self.std = Standardizer.load(d / "standardizer.json")
        self.threshold = self.cfg["threshold"]
        requested_device = os.getenv("TORCH_DEVICE", "auto").lower()
        if requested_device == "auto":
            requested_device = "cuda" if torch.cuda.is_available() else "cpu"
        if requested_device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("TORCH_DEVICE=cuda demandé, mais aucun GPU CUDA n'est accessible")
        self.device = torch.device(requested_device)
        self.net = LSTMDetector(self.cfg["F"], self.cfg["hidden"])
        self.net.load_state_dict(torch.load(d / "lstm_vision.pt", map_location="cpu"))
        self.net.to(self.device)
        self.net.eval()

    def predict(self, window):
        w = np.asarray(window, dtype=np.float64)

        assert w.shape == (self.cfg["T"],  N_FEATURES), f"fenêtre attendue (T, {N_FEATURES}), reçu {w.shape}"
        z = self.std.transform(w, add_missing_flag=self.cfg["add_missing_flag"])[None]  # NaN -> 0 ici aussi
        with torch.no_grad():
            return float(torch.sigmoid(self.net(torch.from_numpy(z).to(self.device)))[0])
