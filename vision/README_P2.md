# Livraison P1 → P2 : événements de la chaîne Vision

## 0. Les 5 points à lire en premier

1. **Deux tables, deux rôles.** `events_lstm.csv` = les vraies alertes du LSTM (ce que tu recevras en production) : **seule table pour évaluer**. `events_complement.csv` = négatifs ajoutés par P1 : **pour entraîner seulement**.
2. **Peu de fausses alertes réelles** : 99 événements LSTM au seuil 0,586, dont 95 vraies chutes (95 chutes détectées sur 96) et **4 fausses alertes** sur 31 vidéos normales. Le LSTM est bon sur Le2i, et Le2i contient peu de situations difficiles. **Le taux du fichier méta (≈ 29 fausses alertes par heure) est un artefact de durée** : 4 alertes sur seulement 0,139 h (≈ 8 min) de vidéos normales. Ce n'est pas une mesure de production et il ne faut pas le citer tel quel. Les chiffres de filtrage sont indicatifs tant que les vidéos filmées par l'équipe (tâche 9 de P1) ne sont pas intégrées.
3. **Les négatifs du complément ne sont pas des erreurs du LSTM, et ce sont des négatifs faciles.** On a pris, dans chaque vidéo normale, les fenêtres à plus forte probabilité restées sous le seuil, mais le LSTM est très sûr de lui sur ces vidéos : `confiance` médiane 0,01 (contre 0,72 pour les 4 vraies fausses alertes et 0,99 pour les chutes). **Entraîner avec ce complément en gardant `confiance` apprend un raccourci inutile** (confiance basse = négatif), alors que toutes les alertes reçues en production ont une confiance ≥ 0,586. Utiliser le complément **sans `confiance`**, et évaluer sur `events_lstm`.
4. **`confiance` écrase tout le reste.** Entraîner et comparer deux Random Forest : avec et sans `confiance`. Si le second est mauvais, le filtre ne tient que par `confiance`.
5. **Les colonnes `extra_*` ne font pas partie du contrat MQTT v1.0.** En production, l'agent Vision n'enverra que `confiance`, `duree_sol_s`, `vitesse_descente`, `mouvement_apres_chute`. Or `extra_vitesse_tronc` est la variable qui sépare le mieux (environ 135 contre 25). Deux choix à trancher avec P1 et P7 : (a) entraîner le modèle livré uniquement sur les 4 champs du contrat ; (b) demander un contrat v1.1 qui ajoute `extra_vitesse_tronc`. Les `extra_*` restent utiles pour l'analyse et le rapport.

## 1. Fichiers

| Fichier | Rôle |
|---|---|
| `events_lstm.csv` | alertes du LSTM, seuil de production 0,586, une ligne par événement |
| `events_complement.csv` | négatifs échantillonnés (`source = echantillon`) |
| `duree_videos.csv` | durée de chaque vidéo (fausses alertes par heure) |
| `meta_export_P2.json` | paramètres, comptages, fausses alertes par heure, chutes détectées et manquées |
| `export_p2.py` | régénère tout |

Source des probabilités : LSTM validé en **leave-one-scene-out** (4 scènes Le2i). Chaque probabilité est **hors échantillon** : la vidéo n'était pas dans l'entraînement du modèle qui la note.

## 2. Comment un événement est construit

- Fenêtre de 30 images à 15 fps (2 s). `t_alerte_s` = instant où l'agent décide (fin de la fenêtre).
- Les fenêtres successives au-dessus du seuil sont regroupées en un événement, avec un cooldown de 10 s (même logique que l'agent).
- `label = 1` si une fenêtre de l'événement chevauche une vraie chute annotée, sinon `0` (fausse alerte).
- Négatifs du complément : uniquement dans les vidéos normales, fenêtres `y = 0` sous le seuil, classées par probabilité décroissante, espacées d'au moins 10 s entre elles et des alertes LSTM de la même vidéo (5 par vidéo et par graine par défaut).

## 3. Dictionnaire des colonnes

| Colonne | Définition exacte (`event_features.py`) |
|---|---|
| `event_id` | `video\|s<graine>\|<n>` (alertes LSTM) ou `video\|s<graine>\|n<n>` (négatifs échantillonnés) |
| `video`, `scene`, `video_type` | vidéo, scène Le2i, `chute` ou `normale` |
| `t_alerte_s` | instant de l'alerte (s) |
| `confiance` | probabilité du LSTM à l'instant de l'alerte |
| `label` | 1 = vraie chute, 0 = fausse alerte (**cible**) |
| `seed`, `thr`, `source` | graine, seuil, `lstm_loso` ou `echantillon` |
| `vitesse_descente` | **max** de `d_hip_y` (valeur signée) sur la fenêtre de 30 images qui a déclenché l'alerte |
| `duree_sol_s` | secondes, dans les **2 s après** l'alerte, où `trunk_angle` ≥ 60°. **Plafonnée à 2,0** |
| `mouvement_apres_chute` | moyenne de \|`d_hip_y`\| sur les 2 s après l'alerte |
| `extra_vitesse_tronc` | max de \|`d_trunk_angle`\| sur la fenêtre avant l'alerte (hors contrat) |
| `extra_mouvement_tronc` | moyenne de \|`d_trunk_angle`\| sur les 2 s après (hors contrat) |
| `extra_nan_apres` | part de valeurs manquantes sur les 2 s après (hors contrat) |
| `extra_duree_observee` | durée réellement observée après l'alerte (< 2 s si la vidéo se termine) |
| `tronque` | 1 si `extra_duree_observee` < 2 s (la vidéo finit avant la fin de l'horizon), sinon 0 |

Colonnes à **ne pas** utiliser comme variables d'entrée : `tronque`, `extra_duree_observee`, `event_id`, `video`, `scene`, `video_type`, `t_alerte_s`, `label`, `seed`, `thr`, `source`. `video_type` est presque équivalent à `label`.

## 4. Pièges liés aux variables

- **`duree_sol_s` est plafonnée à 2,0** (c'est l'horizon d'observation). Pour toutes les chutes elle vaut 2,0 et pour les négatifs 0,0 : elle sépare presque parfaitement ici mais ne dit que « au sol sur tout l'horizon ou non ». Si on veut une vraie durée, il faut un horizon plus long (par exemple 3 s), ce qui retarde la décision ; le budget visé pour l'étape Vérification est d'environ 3 s. À décider avec P1.
- **Les variables « après l'alerte » demandent d'attendre 2 s** avant de décider. L'agent doit donc retenir l'alerte 2 s avant de la publier, ou P2 doit attendre ce délai. Cela compte dans la latence de bout en bout.
- **NaN possibles** (`duree_sol_s`, `mouvement_apres_chute` si les points du corps sont perdus après la chute). Imputer ou utiliser un modèle qui accepte les NaN ; `extra_nan_apres` indique l'ampleur.
- **Observation tronquée** : si `extra_duree_observee` < 2, `duree_sol_s` est sous-estimée parce que la vidéo finit. Ces lignes sont à écarter ou à traiter à part ; le script les signale (22 sur 143 dans l'export actuel). En production le flux ne s'arrête pas : cette troncature est un artefact du jeu de données. Répartition actuelle : 10 vraies chutes (sur 95), 1 fausse alerte LSTM (sur 4) et 11 négatifs échantillonnés (sur 44). Colonne `tronque` : **ne pas l'utiliser comme variable d'entrée** (ni `extra_duree_observee`) ; écarter les lignes `tronque = 1` pour entraîner le Random Forest et pour mesurer le filtre, mais les garder pour compter les chutes détectées par le LSTM (cela ne dépend pas des variables).
- `vitesse_descente` et `mouvement_apres_chute` séparent faiblement entre vraies et fausses alertes.

## 5. Règles d'utilisation

1. **Entraînement** : `events_lstm` + `events_complement`, découpés **par scène** (ou par vidéo), jamais par événement.
2. **Évaluation et chiffres du rapport** : uniquement `events_lstm` (`source = lstm_loso`), au seuil 0,586. Mesurer aussi par chute (une chute est confirmée si au moins un de ses événements l'est), pas seulement par événement. Le rappel passe en priorité : mieux vaut une fausse alerte de plus qu'une chute manquée.
3. **Plusieurs graines** : les mêmes vidéos réapparaissent. Découper d'abord par vidéo, puis garder toutes les graines d'une vidéo du même côté.
4. **Fausses alertes par heure** : (événements `label = 0` de `events_lstm` sur vidéos `normale`) / (somme de `duree_evaluee_s` des vidéos normales / 3600). Le calcul est déjà dans `meta_export_P2.json`. Les vidéos normales Le2i sont courtes : le taux a une grande incertitude, ne pas le présenter comme une mesure de production. Les négatifs échantillonnés **n'entrent jamais** dans ce calcul.
5. **Compléter** avec les événements simulés de P2 (`source = simule`) si besoin.

## 6. Limites connues (à citer dans le rapport)

- Très peu de fausses alertes réelles : le filtre est entraîné avec des négatifs complémentaires mais évalué uniquement sur les alertes réelles du LSTM. Résultats indicatifs jusqu'à l'intégration des vidéos de l'équipe (P1 tâche 9, P2 tâche 8).
- Les variables « 2e caméra » et « heure » du guide n'existent pas dans Le2i : à simuler ou à retirer.
- Home_02 est une scène fragile (beaucoup de NaN) : donner son score à part.
- Pas d'identité de personne dans Le2i : le découpage par scène protège du décor, pas totalement de la personne.

## 7. Régénérer

```
python export_p2.py                                   # seuil 0,586, graine 0
python export_p2.py --seeds 0 1 2 3 4 --n-neg 5       # plus de lignes, plusieurs graines
```

8. UR Fall : fausses alertes réelles supplémentaires (events_urfall.csv)
Source : LSTM final (entraîné sur Le2i seulement), seuil figé 0,586, 70 séquences UR Fall (30 chutes, 40 normales). Aucun réglage fait sur UR Fall.
Résultat du LSTM : 21 chutes sur 21 détectées parmi les séquences évaluables (9 chutes sont trop courtes pour une fenêtre de 30 images), mais 22 séquences normales sur 39 avec alerte. Le LSTM ne généralise donc pas mieux que la baseline sur les fausses alertes : c'est la situation où le filtre de P2 sert.
label = 0 : fausse alerte sûre (séquence normale). label = -1 : événement d'une séquence de chute, non annoté : ne pas l'utiliser comme étiquette.
Évaluer au niveau de la séquence : une chute est bien traitée si au moins un de ses événements est confirmé ; une séquence normale est bien traitée si aucun de ses événements n'est confirmé.
Découpage : leave-one-group-out avec 5 groupes (les 4 scènes Le2i + UR_Fall). Ne jamais séparer les événements d'une même séquence entre entraînement et test, et ne rien régler (seuil, hyperparamètres) sur le groupe laissé de côté. Entraîner sur tout puis tester sur UR Fall donne une estimation externe honnête ; le modèle livré peut ensuite être entraîné sur tous les groupes.
Limites : une seule « scène » UR_Fall, séquences normales très courtes (0,083 h au total) donc pas de taux par heure ; mêmes règles que plus haut pour tronque (écarter tronque = 1).