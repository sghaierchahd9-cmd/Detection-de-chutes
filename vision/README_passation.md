# Passation Vision partie A → partie B

Données prêtes, baseline évaluée, protocole figé. Voir `CONTRAT.md` pour l'interface.

## 1. Ce que tu reçois

| Fichier | Rôle |
|---|---|
| `windows.npz` | fenêtres (30, 7) et étiquettes (généré avec `smooth_s = 0.1`) |
| `splits/split_scenes.json` | découpage figé : 4 folds leave-one-scene-out, validation par vidéo |
| `features.py` | **source unique** du calcul des indicateurs (`ALL_FEATURES`, `compute_features`, `StreamingFeatures`) |
| `config.yaml` | paramètres figés |
| `data_utils.py` | chargement, folds, standardisation (train seulement), poids de classes, mesures du protocole |
| `baseline.py`, `baseline_urfall.py`/`eval_ur.py`, `diag_ur.py` | baseline par règles et test externe UR Fall |
| `test_coherence.py` | prouve que l'agent calcule les mêmes valeurs que l'entraînement |
| `CONTRAT.md` | interface à valider ensemble |

## 2. Démarrage rapide

```python
from data_utils import load_windows, load_splits, fold_indices, Standardizer, class_weights, protocol_metrics

data  = load_windows("windows.npz")                      # X (N, 30, 7), y, vid, scene, start, nan_frac
split = load_splits("splits/split_scenes.json")

for fold in split["folds"]:
    idx = fold_indices(data, split, fold["test_scene"])  # idx["train"], idx["val"], idx["test"] (ambiguës exclues)
    std = Standardizer().fit(data["X"][idx["train"]])    # statistiques du train seulement
    Xtr = std.transform(data["X"][idx["train"]])         # NaN -> 0 après standardisation
    ytr = data["y"][idx["train"]]
    w   = class_weights(ytr)                             # {0: ~0.6, 1: ~3} environ
    # ... entraîner, choisir le seuil sur idx["val"], puis :
    # pred = (confiance_test > seuil)
    # res = protocol_metrics(pred, data["y"][idx["test"]], data["vid"][idx["test"]])
std.save("models/standardizer.json")                     # à recharger dans l'agent
```

## 3. Format de `windows.npz`

| Clé | Contenu |
|---|---|
| `X` | float32 `(N, 30, 7)`. Colonnes dans l'ordre de `features.ALL_FEATURES` : trunk_angle, head_hip, hip_y, bbox_ratio, d_trunk_angle, d_head_hip, d_hip_y |
| `y` | 1 = chute, 0 = normal, −1 = ambiguë (à exclure) |
| `vid`, `scene` | vidéo et scène (Coffee_room_01, Coffee_room_02, Home_01, Home_02) |
| `start` | image de départ de la fenêtre |
| `nan_frac` | part de NaN dans la fenêtre (les NaN sont conservés) |
| `feature_names`, `smooth_s` | ordre des colonnes et lissage utilisés (contrôle) |

Chiffres : 127 vidéos (96 avec chute, 31 normales), 3964 fenêtres (579 positives, 3167 négatives, 218 ambiguës), environ 1 positive pour 5,5 négatives.

## 4. Score à battre (même protocole que le tien)

Baseline par règles, `smooth_s = 0,1`, seuils choisis par fold sur 3 scènes, mesurés sur la 4ᵉ :

| Mesure | Baseline |
|---|---|
| F1 par fenêtre (LOSO) | **0,79** (P 0,83, R 0,75) |
| Chutes détectées | **82/96** |
| Vidéos normales avec alerte | **7/31** |
| UR Fall (séquence, strict) | **20/30** chutes, **20/40** normales avec alerte |

| Scène | P | R | F1 | Chutes | Normales avec alerte |
|---|---|---|---|---|---|
| Coffee_room_01 | 0,96 | 0,80 | 0,87 | 40/47 | 0/0 |
| Coffee_room_02 | 0,58 | 0,76 | 0,66 | 11/12 | 5/8 |
| Home_01 | 0,80 | 0,77 | 0,78 | 26/30 | 0/0 |
| Home_02 | 0,75 | 0,42 | 0,54 | 5/7 | 2/23 |

**Où tu as le plus à gagner : les fausses alertes** (23 % des vidéos normales Le2i, 50 % sur UR Fall), surtout sur les gestes où le corps finit couché. Home_02 (R 0,42) est bruitée : à rapporter à part.

## 5. Règles à respecter
1. **Même protocole** : exclure les ambiguës, découper par scène, ne jamais découper par fenêtre (les fenêtres voisines se chevauchent sur 25 images sur 30). Rapporter les 3 mesures, pas seulement le F1.
2. **Standardisation sur le train seulement**, sauvegardée et réutilisée par l'agent.
3. **NaN → 0 après standardisation** ; ne pas supprimer les fenêtres à NaN élevé.
4. **Poids de classes** (déséquilibre 1 / 5,5). Évaluer aussi par chute.
5. **Ne jamais régler sur UR Fall** : c'est le test externe.
6. **Ne pas réécrire le calcul des indicateurs** : l'agent importe `features.py`.

## 6. Agent : calcul en direct

```python
from features import StreamingFeatures

sf = StreamingFeatures(img_h=480)          # hauteur réelle de l'image
while True:                                # une image à 15 fps (sous-échantillonner la webcam avant)
    xy, vis = pose(frame)                  # 33 points MediaPipe : xy en PIXELS (x*largeur, y*hauteur), vis (33,)
    sf.update(xy, vis)
    w = sf.window()                        # None pendant environ 2,4 s (6 images de warmup + 30)
    if w is not None:
        confiance = model.predict(w)       # fenêtre brute (30, 7) ; le modèle standardise lui-même
```
Vérification : `python test_coherence.py points.npy LARGEUR HAUTEUR --fps FPS` (calcul d'un coup vs image par image : écart max attendu ≈ 0).

## 7. Reproduire les données
```
python build_features.py --dataset le2i   --out features15
python build_windows.py  --features-dir features15 --out windows.npz
python make_splits.py    windows.npz               # écrit splits/split_scenes.json (à committer, puis ne plus toucher)
python baseline.py       windows.npz               # scores de la baseline
python test_coherence.py                           # cohérence entraînement / agent (synthétique)
```

## 8. Limites connues
- Pas d'identité de personne dans Le2i : le split par scène protège du décor, pas totalement de la personne.
- Home_02 : 43 fenêtres positives, 42 % très incomplètes (plus de 30 % de NaN).
- Les fenêtres d'une même chute ne sont pas indépendantes : 579 positives ne valent pas 579 exemples.
- Peu de vidéos normales dans certaines scènes (0 dans Coffee_room_01 et Home_01, 8 dans Coffee_room_02) : fausses alertes mesurées sur peu de vidéos.
- UR Fall : évaluation par séquence (pas d'annotations d'images) ; 10 séquences trop courtes pour une fenêtre complète.
- Le modèle voit 2 s : il peut buter sur les mêmes gestes que la baseline (se coucher). Du contexte côté agent (durée au sol, mouvement après la chute) est une piste.
- `d_hip_y` sépare mal les classes (utile pour le LSTM, pas pour la baseline).

## 9. À valider ensemble
Cadence 15 fps, où tourne l'agent (PC, Raspberry Pi, passerelle : change les contraintes de vitesse du modèle), règle des NaN, format du message MQTT (avec P6). Voir la liste à cocher dans `CONTRAT.md`.
