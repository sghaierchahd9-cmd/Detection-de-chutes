import json, pathlib
import numpy as np
import torch, torch.nn as nn
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, confusion_matrix, precision_recall_curve

torch.manual_seed(0)

# ---------- 1. Données factices ----------
rng = np.random.default_rng(0)
N, T, F = 1000, 30, 6
X = rng.normal(size=(N, T, F)).astype("float32")
y = (rng.random(N) < 0.10).astype("float32")
X[y == 1, 15:, 0] += 2.0

# ---------- 2. Split train / val / test ----------
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=0)
Xtr, Xva, ytr, yva = train_test_split(Xtr, ytr, test_size=0.2, stratify=ytr, random_state=1)

# ---------- 3. Normalisation (paramètres appris sur le TRAIN) ----------
mean = Xtr.mean(axis=(0, 1))
std = Xtr.std(axis=(0, 1)) + 1e-8
norm = lambda a: ((a - mean) / std).astype("float32")
Xtr, Xva, Xte = norm(Xtr), norm(Xva), norm(Xte)

# ---------- 4. Modèle ----------
class LSTMDetector(nn.Module):
    def __init__(self, f, h=32):
        super().__init__()
        self.lstm = nn.LSTM(f, h, batch_first=True)
        self.fc = nn.Linear(h, 1)
    def forward(self, x):
        _, (hn, _) = self.lstm(x)
        return self.fc(hn[-1]).squeeze(-1)

model = LSTMDetector(F)
pos_weight = torch.tensor((ytr == 0).sum() / (ytr == 1).sum())
loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
opt = torch.optim.Adam(model.parameters(), lr=3e-3)

# ---------- 5. Entraînement par mini-lots ----------
Xt, yt = torch.tensor(Xtr), torch.tensor(ytr)
Xv, yv = torch.tensor(Xva), torch.tensor(yva)
BATCH, EPOCHS = 64, 40

best_val, best_state, wait, PATIENCE = float("inf"), None, 0, 8

for epoch in range(EPOCHS):
    model.train()
    perm = torch.randperm(len(Xt))
    total = 0.0
    for i in range(0, len(Xt), BATCH):
        idx = perm[i:i + BATCH]
        opt.zero_grad()
        loss = loss_fn(model(Xt[idx]), yt[idx])
        loss.backward()
        opt.step()
        total += loss.item() * len(idx)

    model.eval()
    with torch.no_grad():
        val_loss = loss_fn(model(Xv), yv).item()

    if val_loss < best_val:                       # nouvelle meilleure validation
        best_val, wait = val_loss, 0
        best_state = {k: v.clone() for k, v in model.state_dict().items()}
    else:
        wait += 1

    if epoch % 5 == 0:
        print(f"epoch {epoch:2d}  train = {total/len(Xt):.4f}  val = {val_loss:.4f}")
    if wait >= PATIENCE:
        print(f"arrêt anticipé à l'epoch {epoch} (meilleure val = {best_val:.4f})")
        break

model.load_state_dict(best_state)                 # on revient aux meilleurs poids

def proba_of(a):
    model.eval()
    with torch.no_grad():
        return torch.sigmoid(model(torch.tensor(a))).numpy()

# ---------- 6. Seuil choisi sur la VALIDATION ----------
pva = proba_of(Xva)
prec, rec, thr = precision_recall_curve(yva, pva)
ok = rec[:-1] >= 0.95
seuil = float(thr[ok].max())
print(f"seuil choisi sur validation : {seuil:.3f}")

# ---------- 7. Évaluation sur le TEST (une seule fois) ----------
pred = proba_of(Xte) >= seuil
print(confusion_matrix(yte, pred))
print(classification_report(yte, pred, digits=3))

# ---------- 8. Export : modèle + seuil + normalisation ----------
out = pathlib.Path(__file__).resolve().parents[2] / "models"
out.mkdir(exist_ok=True)
torch.save(model.state_dict(), out / "lstm_vision.pt")
(out / "lstm_vision.json").write_text(json.dumps(
    {"F": F, "T": T, "threshold": seuil,
     "mean": mean.tolist(), "std": std.tolist()}, indent=2))
print("exporté dans", out)