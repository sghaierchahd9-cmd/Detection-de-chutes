# Livraison P1 → P2 : événements de la chaîne Vision

Contenu de la livraison :

| Fichier | Rôle |
|---|---|
| `events_pour_P2.csv` | une ligne par alerte candidate du LSTM (tâches 4, 5 de P2) |
| `duree_videos.csv` | durée évaluée de chaque vidéo (tâche 7 : fausses alertes par heure) |
| `meta_export_P2.json` | paramètres de l'export, comptages, fausses alertes par heure |
| `export_p2.py` | script qui régénère les trois fichiers |

## 1. D'où viennent les événements

- Modèle : LSTM de P1, validé en **leave-one-scene-out** (4 scènes Le2i : Coffee_room_01, Coffee_room_02, Home_01, Home_02).
- Chaque probabilité est **hors échantillon** : la vidéo n'a jamais été vue à l'entraînement du modèle qui la note. Les chiffres sont donc honnêtes.
- Un événement = une alerte candidate. Les fenêtres consécutives au-dessus du seuil sont regroupées ; une nouvelle alerte n'est ouverte qu'après un cooldown de 10 s (même logique que l'agent).
- Fenêtre : 30 images à 15 fps (2 s). `t_alerte_s` est l'instant où l'agent décide (fin de la fenêtre).
- `label = 1` si une fenêtre de l'événement chevauche une vraie chute annotée, sinon `0` (fausse alerte).

## 2. Dictionnaire des colonnes de `events_pour_P2.csv`

| Colonne | Sens |
|---|---|
| `event_id` | identifiant unique `video|s<seed>|<n>` |
| `video`, `scene` | vidéo Le2i et sa scène |
| `video_type` | `chute` (vidéo contenant une chute) ou `normale` |
| `t_alerte_s` | instant de l'alerte dans la vidéo (s) |
| `confiance` | probabilité du LSTM à l'instant de l'alerte (0 à 1) |
| `label` | 1 = vraie chute, 0 = fausse alerte (**c'est la cible**) |
| `seed`, `thr` | graine du LSTM et seuil de détection utilisés |
| `source` | `lstm_loso` ici ; réservé pour distinguer d'éventuels négatifs échantillonnés ou simulés |
| `vitesse_descente`, `duree_sol_s`, `mouvement_apres_chute` | les 3 variables du contrat (voir limites) |
| `extra_vitesse_tronc`, `extra_mouvement_tronc`, `extra_nan_apres` | variables supplémentaires calculées par `event_features.py` à l'instant de décision |

Colonnes à **ne pas** utiliser comme variables d'entrée : `event_id`, `video`, `scene`, `video_type`, `t_alerte_s`, `label`, `seed`, `thr`, `source`.
`video_type` est quasi équivalent à `label` : l'utiliser reviendrait à tricher.

## 3. Règles d'utilisation (importantes)

1. **Découper par vidéo ou par scène, jamais par événement.** Les événements d'une même vidéo ne sont pas indépendants. Le plus propre : valider par scène (comme P1).
2. **Ne pas mélanger les graines entre train et test.** Un même événement réapparaît avec plusieurs graines. Si le fichier contient plusieurs graines, découper d'abord par vidéo, puis garder toutes les graines du même côté.
3. **Seuil.** `thr` du fichier est un seuil de *détection de candidats* (0,2 ou 0,5), plus bas que le **seuil de production 0,586** du modèle exporté. À 0,586 il y a environ 4 vidéos normales sur 31 avec une alerte. Pour P2, la vraie population de fausses alertes en production est celle de 0,586.
4. **Privilégier le rappel** (consigne du guide) : mesurer en priorité les vraies chutes manquées par le filtre.
5. **Évaluer par chute, pas seulement par événement.**

## 4. Fausses alertes par heure (tâche 7)

- `duree_videos.csv` donne, par vidéo, `duree_video_s` (durée totale à 15 fps) et `duree_evaluee_s` (durée réellement couverte par les fenêtres, un peu plus courte à cause du warmup de 6 images).
- Formule : fausses alertes par heure = (nombre d'événements `label = 0` sur vidéos `normale`) / (somme de `duree_evaluee_s` des vidéos normales / 3600).
- Le calcul est déjà fait dans `meta_export_P2.json` (`fausses_alertes_par_heure_moyenne`, moyenne sur les graines). **Attention : les vidéos normales Le2i sont courtes (quelques minutes en tout) : l'intervalle d'incertitude est large.** Ne pas présenter ce chiffre comme une mesure de production.
- Un événement `label = 0` sur une vidéo `chute` (alerte hors de la chute annotée) n'entre pas dans ce calcul.

## 5. Limites connues (à citer dans le rapport)

- **Très peu de négatifs** : environ 5 à 9 fausses alertes sur 104 événements. Un Random Forest entraîné seul là-dessus apprendra surtout « tout est une chute ». Pistes : multi-graines, ajout des événements simulés de P2 (colonne `source = simule`), ou négatifs échantillonnés sur des instants à fort mouvement des vidéos normales.
- **`duree_sol_s` vaut 2,0 pour toutes les chutes** : probablement saturée par `--horizon 2.0`. À vérifier dans `event_features.py` avant de la présenter comme discriminante ; sinon elle signifie seulement « au sol à l'horizon ».
- `vitesse_descente` et `mouvement_apres_chute` séparent faiblement (médianes 0,39 contre 0,14 à thr 0,2 ; 0,04 contre 0,05). Les plus discriminantes : `confiance` (0,99 contre 0,34 à thr 0,2) et `extra_vitesse_tronc` (135 contre 25).
- **`confiance` domine** et peut masquer les autres variables : tester un Random Forest avec et sans elle.
- Les variables « 2e caméra » et « heure » citées dans le guide n'existent pas dans Le2i : les simuler ou les retirer.
- Home_02 est une scène fragile (beaucoup de NaN dans les chutes) : donner son score séparément.
- Pas d'identité de personne dans Le2i : le découpage par scène protège du décor, pas totalement de la personne.

## 6. Régénérer

```
python export_p2.py --thr 0.2 --seeds 0 1 2 3 4     # plus de négatifs, plusieurs graines
python export_p2.py --thr 0.586 --seeds 0           # population réaliste de production
```
