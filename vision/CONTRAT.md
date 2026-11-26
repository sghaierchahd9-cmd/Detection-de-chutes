# CONTRAT.md : interface Vision (partie A ↔ partie B)

Signé par Chahd (A : données, indicateurs, baseline) et Eya (B : modèle, Agent Vision).
Toute modification de ce fichier se discute à deux, puis `windows.npz` et le modèle sont régénérés.

## 1. Points du corps
- MediaPipe Pose : **33 points × (x, y, visibilité)**, coordonnées **normalisées** (0 à 1). Fichier de points : tableau `(T, 33, 4)`.
- Conversion en pixels : `x × largeur`, `y × hauteur` (voir `features.load_keypoints`).
- Un point est mis à **NaN** si sa visibilité est inférieure à `vis_min` (`config.yaml`), x et y ensemble.
- Seuls les points 0 (nez), 11-12 (épaules), 23-24 (hanches) servent aux indicateurs.

## 2. Cadence
- **15 images par seconde** (`target_fps`). 30 images = 2 secondes.
- Hors ligne : rééchantillonnage avec `prepare.resample_indices`.
- **Agent : sous-échantillonner le flux à 15 fps AVANT d'appeler `StreamingFeatures.update`.**

## 3. Indicateurs (l'ordre compte, un décalage casse le modèle sans message d'erreur)
Source unique : `features.ALL_FEATURES` (jamais recopier la liste à la main).

| # | Nom | Définition |
|---|---|---|
| 0 | trunk_angle | angle du tronc par rapport à la verticale, en degrés (0 = debout ; peut dépasser 90° si les épaules sont sous les hanches dans l'image) |
| 1 | head_hip | (y_hanches − y_nez) / longueur du tronc, sans unité |
| 2 | hip_y | hauteur des hanches / hauteur de l'image (0 = haut, 1 = bas) |
| 3 | bbox_ratio | largeur / hauteur de la boîte englobante des points visibles |
| 4 | d_trunk_angle | vitesse de trunk_angle (après lissage causal) |
| 5 | d_head_hip | vitesse de head_hip (après lissage causal) |
| 6 | d_hip_y | vitesse de hip_y (après lissage causal) |

- **Tout est causal** : la valeur à l'image t n'utilise que les images ≤ t (remplissage des trous, lissage, vitesses).
- Les **6 premières images** d'un flux n'ont pas de vitesse valide (NaN sur les colonnes 4 à 6).
- **Un seul code de calcul** : `features.py`. L'agent l'importe tel quel (`StreamingFeatures`), il ne réécrit rien.

## 4. Fenêtre et étiquettes
- Forme d'une fenêtre : **(30, 7)**, `float32`. En entraînement, pas de 5 images entre deux fenêtres.
- Étiquette : **1** = chute (au moins 50 % de la chute dans la fenêtre), **0** = normal, **−1** = ambiguë (**exclue** de l'entraînement et de l'évaluation).
- Les NaN sont **conservés** dans `windows.npz`.

## 5. Traitement avant le modèle (à appliquer à l'identique en production)
- **Standardisation** : moyenne et écart-type par indicateur, calculés sur le **train seulement**, sauvegardés (`models/standardizer.json`) et rechargés par l'agent (`data_utils.Standardizer`).
- **NaN** : remplacés par 0 **après** standardisation. Indicateur de valeur manquante en option (`add_missing_flag`) ; si activé, la forme d'entrée devient (30, 14) et ce contrat est mis à jour.
- On **ne supprime pas** les fenêtres à NaN élevé (on retirerait surtout des chutes de Home_02).

## 6. Interface du modèle
```
predict(fenetre)  ->  confiance entre 0 et 1
```
- `fenetre` : tableau **brut** (30, 7) tel que renvoyé par `StreamingFeatures.window()` (non standardisé, avec NaN).
- Le modèle exporté contient lui-même la standardisation et le remplacement des NaN.
- Le **seuil de décision** est choisi sur la validation (par vidéo ou scène), puis fixé avec le modèle : `model/threshold.json`.

## 7. Protocole d'évaluation (commun à la baseline et au LSTM)
- Découpage figé : **`splits/split_scenes.json`** (créé par A avec `make_splits.py`, **intouchable** ensuite).
- Leave-one-scene-out sur 4 scènes ; validation interne **par vidéo**, jamais par fenêtre.
- Mesures : P / R / F1 par fenêtre ; chutes détectées /96 ; vidéos normales avec au moins une alerte /31 (`data_utils.protocol_metrics`). Évaluer aussi par scène, Home_02 à part.
- Test externe : UR Fall (70 séquences, niveau séquence), seuils figés, **jamais utilisé pour régler**.

## 8. Paramètres figés (`config.yaml`)
`target_fps: 15`, `window: 30`, `window_step: 5`, `pos_frac: 0.5`, `smooth_s: 0.1`, `speed_lag_s: 0.4`, `k_gap_s: 0.12`.
Baseline : S1 = 50, S2 = −0,5, S3 = 50.

## 9. Message MQTT et topics
**À compléter avec P6 (contrat d'équipe)** : noms de topics, format JSON, QoS 1. Champs prévus côté Vision : confiance, durée au sol, vitesse de descente, mouvement après chute.

## 10. Validation
- [ ] `k_gap_s` = 0,12 s
- [ ] ordre des 7 indicateurs = `features.ALL_FEATURES`
- [ ] forme (30, 7), étiquettes 0 / 1 / −1
- [ ] cadence 15 fps
- [ ] où tourne l'agent (PC, Raspberry Pi, passerelle) : ______

