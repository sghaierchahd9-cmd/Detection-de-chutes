# Passation Vision partie A → partie B

Données prêtes, baseline évaluée, protocole figé. Voir `CONTRAT.md` pour l'interface.

## 1. Ce que tu reçois

| Fichier | Rôle |
|---|---|
| `windows.npz` | fenêtres (30, 7) et étiquettes (généré avec `smooth_s = 0.1`) |
| `splits/split_scenes.json` | découpage figé : 4 folds leave-one-scene-out, validation par vidéo |
| `features.py` | **source unique** du calcul des indicateurs (`ALL_FEATURES`, `compute_features`, `StreamingFeatures`) et du sous-échantillonnage en direct (`FrameSubsampler`) |
| `config.yaml` | paramètres figés |
| `data_utils.py` | chargement, folds, standardisation (train seulement), poids de classes, mesures du protocole |
| `baseline.py`, `baseline_urfall.py`/`eval_ur.py`, `diag_ur.py` | baseline par règles et test externe UR Fall |
| `test_coherence.py` | prouve que l'agent calcule les mêmes valeurs que l'entraînement, et que `FrameSubsampler` choisit les mêmes images que `prepare.resample_indices` |
| `make_split.py` | crée `splits/split_scenes.json` (à ne pas relancer : le split est figé) |
| `CONTRAT.md` | interface à valider ensemble |

## 2. Démarrage rapide

```python
from data_utils import load_windows, load_splits, fold_indices, Standardizer, class_weights, protocol_metrics

data  = load_windows("windows.npz")                      # X (N, 30, 7), y, vid, scene, start, nan_frac
split = load_splits("splits/split_scenes.json")

# 1) ÉVALUATION : un standardiseur PAR FOLD, jamais sauvegardé
for fold in split["folds"]:
    idx = fold_indices(data, split, fold["test_scene"])  # idx["train"], idx["val"], idx["test"] (ambiguës exclues)
    std = Standardizer().fit(data["X"][idx["train"]])    # statistiques du train seulement
    Xtr = std.transform(data["X"][idx["train"]])         # NaN -> 0 après standardisation
    ytr = data["y"][idx["train"]]
    w   = class_weights(ytr)                             # {0: ~0.6, 1: ~3} environ
    # ... entraîner, choisir le seuil sur idx["val"], puis :
    # pred = (confiance_test > seuil)
    # res = protocol_metrics(pred, data["y"][idx["test"]], data["vid"][idx["test"]])

# 2) MODÈLE FINAL (celui de l'agent) : standardiseur ajusté sur exactement les données
#    d'entraînement de ce modèle, sauvegardé AVEC lui.
keep = data["y"] >= 0
std_final = Standardizer().fit(data["X"][keep])
std_final.save("models/standardizer.json")
```

Attention : le `std` de la boucle est celui du **dernier fold** (entraîné sans une scène). Ne le sauvegarde pas pour l'agent.
Si le modèle final est entraîné sur toutes les scènes, il n'a plus de scène de test : les seuils viennent des folds LOSO.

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

Le chiffre de référence est le **LOSO (F1 0,79)**. Les seuils finaux de la baseline (S1 = 50, S2 = −0,5, S3 = 50), choisis sur les 4 scènes, donnent F1 0,82 mais sont optimistes : ne pas les présenter comme une performance.

## 5. Règles à respecter
1. **Même protocole** : exclure les ambiguës, découper par scène, ne jamais découper par fenêtre (les fenêtres voisines se chevauchent sur 25 images sur 30). Rapporter les 3 mesures, pas seulement le F1.
2. **Standardisation sur le train seulement**, sauvegardée avec le modèle final et réutilisée par l'agent (voir §2).
3. **NaN → 0 après standardisation** ; ne pas supprimer les fenêtres à NaN élevé.
4. **Poids de classes** (déséquilibre 1 / 5,5). Évaluer aussi par chute.
5. **Ne jamais régler sur UR Fall** : c'est le test externe.
6. **Ne pas réécrire le calcul des indicateurs ni le sous-échantillonnage** : l'agent importe `features.py` (`StreamingFeatures`, `FrameSubsampler`).

## 6. Agent : calcul en direct

```python
from features import StreamingFeatures, FrameSubsampler

sf  = StreamingFeatures(img_h=480, fps=15)  # hauteur réelle de l'image ; fps = cadence cible (15)
sub = FrameSubsampler(cam_fps=30)           # cadence RÉELLE de la caméra (doit être >= 15)

while True:
    frame = cam.read()                      # une image native de la caméra
    if not sub.keep():                      # image non gardée : on passe à la suivante
        continue
    xy, vis = pose(frame)                   # 33 points MediaPipe : xy en PIXELS (x*largeur, y*hauteur), vis (33,)
    sf.update(xy, vis)
    w = sf.window()                         # None pendant environ 2,4 s (6 images de warmup + 30)
    if w is not None:
        confiance = model.predict(w)        # fenêtre brute (30, 7) ; le modèle standardise lui-même
```

`FrameSubsampler` applique en direct la même sélection d'images que `prepare.resample_indices` à l'entraînement (image native `n` gardée si `n = round(k × cam_fps / 15)`). À 30 fps, c'est une image sur deux ; à 25 fps, le pas est irrégulier : ne pas coder « une image sur N » à la main.

Vérifications :
- `python test_coherence.py` : indicateurs calculés d'un coup = image par image (données synthétiques), et `FrameSubsampler` = `resample_indices`.
- `python test_coherence.py points.npy LARGEUR HAUTEUR --fps FPS` : même contrôle sur une vraie vidéo (écart max attendu ≈ 0).

## 7. Reproduire les données
```
python build_features.py --dataset le2i   --out features15
python build_windows.py  --features-dir features15 --out windows.npz
python make_split.py     windows.npz               # écrit splits/split_scenes.json (à committer, puis ne plus toucher)
python baseline.py       windows.npz               # scores de la baseline
python test_coherence.py                           # cohérence entraînement / agent (synthétique)
```

## 8. Limites connues
- Pas d'identité de personne dans Le2i : le split par scène protège du décor, pas totalement de la personne.
- Home_02 : 43 fenêtres positives, 42 % très incomplètes (plus de 30 % de NaN).
- Les fenêtres d'une même chute ne sont pas indépendantes : 579 positives ne valent pas 579 exemples.
- Peu de vidéos normales dans certaines scènes (0 dans Coffee_room_01 et Home_01, 8 dans Coffee_room_02) : fausses alertes mesurées sur peu de vidéos.
- Validation interne très petite pour les normales : quand le test est Home_02, le pool n'a que 8 normales, donc la validation en a 2. Les seuils choisis par fold sont instables (S2 de −1,0 à −0,05).
- Les fausses alertes ne sont mesurables que sur 2 folds (Coffee_room_02 et Home_02) : Coffee_room_01 et Home_01 n'ont aucune vidéo normale.
- UR Fall : évaluation par séquence (pas d'annotations d'images) ; 10 séquences trop courtes pour une fenêtre complète ; la cadence de 30 fps est supposée (`fps_source = default`, non lue dans les fichiers).
- Le modèle voit 2 s : il peut buter sur les mêmes gestes que la baseline (se coucher). Du contexte côté agent (durée au sol, mouvement après la chute) est une piste.
- `d_hip_y` sépare mal les classes (utile pour le LSTM, pas pour la baseline).
- `FrameSubsampler` suppose que la caméra tient réellement `cam_fps` : une webcam qui annonce 30 fps mais en livre moins décale la sélection. Mesurer la cadence réelle à l'ouverture de la caméra.

## 9. À valider ensemble
Cadence 15 fps, où tourne l'agent (PC, Raspberry Pi, passerelle : change les contraintes de vitesse du modèle), cadence de la caméra de démo (décide si `FrameSubsampler` reste utile ou si « une image sur deux » suffit), règle des NaN et configuration de la chambre (`AGENT_NAME=vision_chNN`, `CHAMBRE=NN`). Le topic et le format MQTT suivent désormais `CONTRAT_MQTT.md`; voir la liste à cocher dans `CONTRAT.md`.
