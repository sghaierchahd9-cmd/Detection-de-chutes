# P2 — Vérification des alertes

## Modèle entraîné

`agent_verif.py` charge `filtre.joblib` automatiquement s'il est présent. L'artefact livré a été entraîné avec les deux variables disponibles dans le message Vision : `confiance` et `vitesse_descente`. Le seuil choisi pour viser au moins 95 % de rappel est `0.7221`.

L'agent consomme `site/+/chute` et `site/+/annulation`, puis publie une décision unique sur `site/{chambre}/decision`. `ref_id` référence l'identifiant de l'événement Vision et `t_detection` reprend son horodatage. Une annulation ultérieure est enregistrée sans publier une deuxième décision. Aucun champ `score` n'est envoyé, car les probabilités du Random Forest n'ont pas été calibrées.

## Augmentation des fausses alertes

Le fichier source `vision/events_pour_P2.csv` avait 96 événements, dont seulement 3 fausses alertes. Pour obtenir plus d'exemples sans recopier ces trois lignes ni inventer de nouvelles étiquettes, `vision/export_p2.py` a réexporté des candidats hors échantillon avec dix graines, au seuil de production `0.586` et avec le cooldown de 10 secondes. Les labels viennent toujours du chevauchement avec les annotations Le2i.

Le résultat est `events_p2_augmented.csv` : 988 événements, dont 52 labels négatifs (47 sur des vidéos normales et 5 hors de la chute annotée dans des vidéos de chute) et 936 positifs. Les exemples des mêmes vidéos restent dans le même pli de validation.

## Évaluation

Le modèle retenu est un Random Forest simple, avec validation croisée stratifiée en cinq plis groupés par vidéo. Au seuil `0.7221`, les métriques hors pli sont :

- événements : précision 0,962, rappel 0,952, F1 0,957 ; 45 faux rejets parmi 936 vrais événements et 35 fausses alertes conservées parmi 52 ;
- vidéos de chute représentées dans l'échantillon : 94/95 détectées ;
- vidéos normales ayant au moins une alerte candidate dans l'échantillon : 6/10 ont encore au moins une alerte après le filtre.

Le seuil et les métriques sont légèrement optimistes : le seuil a été choisi sur les mêmes prédictions hors pli utilisées pour le rapport. Les 52 négatifs ne couvrent que 14 vidéos distinctes; les lignes issues de plusieurs graines ne sont pas des événements indépendants. Ces résultats servent à valider le raccordement et le filtre, pas à promettre une performance en production.

Les métriques complètes sont dans `filtre_rapport.json`; les paramètres d'export sont dans `meta_p2_augmented.json`.

## Reproduire

```bash
python vision/export_p2.py --data vision/windows.npz --splits vision/splits/split_scenes.json --config vision/config.yaml --features-dir vision/features15 --out machine-learning/events_p2_augmented.csv --out-duree machine-learning/duree_videos_augmented.csv --out-meta machine-learning/meta_p2_augmented.json --thr 0.586 --seeds 0 1 2 3 4 5 6 7 8 9
python machine-learning/model_training.py machine-learning/events_p2_augmented.csv
```

`model_training.py` exige une colonne `video` (ou `video_id`/`id_video`) et au moins cinq vidéos distinctes par classe. Le fichier synthétique `evenements025.csv` ne doit pas servir à entraîner le modèle de production.
# P2 — Agent de vérification (complément de déploiement)

Ce dossier contient le service `agent_verif.py`, le modèle de filtre et les outils de reproductibilité. Le guide ci-dessous détaille l'entraînement et les métriques ; cette section précise son raccordement au système complet.

## Contrat d'exécution

- Entrées MQTT : `site/+/chute` et `site/+/annulation`.
- Sortie : décision sur `site/{chambre}/decision`, avec `ref_id` vers l'événement P1 et l'horodatage de détection.
- L'annulation d'une fausse alerte informe P2 et arrête les relances associées ; les doublons d'un `chute_id` déjà traité ne produisent pas une seconde décision.
- Broker intégré : P5 TLS/mTLS sur `10.10.30.10:8883`. P2 partage l'espace réseau du nœud `clab-gl3-supervision`.
- Conteneur : `gl3-agent-verif`. L'image Docker copie le code P2 et l'artefact `filtre.joblib`.

## Démarrage recommandé

Pour un nouvel utilisateur, préparer la configuration de P3/P4/P7 puis utiliser le lanceur à la racine du dépôt : [`../README.md`](../README.md). Pour un redéploiement limité, depuis Ubuntu/WSL dans `reseau/containerlab/` :

```bash
docker compose --profile vision -p gl3-p5-agents \
  -f docker-compose.agents.yml up --build -d verif
```

Le réseau Containerlab et les certificats de client P5 doivent déjà exister. L'intégration détaillée est dans [`../reseau/containerlab/INTEGRATION_AGENTS_P5.md`](../reseau/containerlab/INTEGRATION_AGENTS_P5.md). Les journaux s'affichent avec `docker logs --tail 100 gl3-agent-verif`.

## Modèle et portée des scores

L'artefact livré utilise les variables disponibles de l'événement Vision (`confiance`, `vitesse_descente`). Le seuil configuré et les résultats de validation sont décrits dans ce README. Les métriques proviennent d'un jeu Le2i augmenté par des candidats hors échantillon ; les vidéos d'une même scène restent groupées. Ces mesures de validation ne sont pas une garantie de performance en production.
