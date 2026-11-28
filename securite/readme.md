# Agent Sécurité (P3) — Détection d'anomalies MQTT

Agent qui apprend le trafic MQTT normal de la flotte d'agents (Vision,
Vérification, Communication, Supervision, Isolement) et repère un
équipement qui se comporte de façon anormale : flood de messages, canal
interdit, connexions multiples, scan de ports. Livre un modèle Isolation
Forest, un score de risque et l'Agent Sécurité qui agit sur ce score.

## État d'avancement

| Tâche | État |
|---|---|
| 1. Environnement + canaux autorisés | ✅ Fait — en attente de réponse de P7 sur 3 points (voir *Questions ouvertes*) |
| 2. Caméras simulées | ✅ `simulateurs/flotte.py` |
| 3. Enregistrement du trafic normal | ✅ 4 scénarios enregistrés et vérifiés |
| 4. Scripts d'attaque | ✅ Les 4 scénarios du contrat (`attaques/`) |
| 5. Extraction des variables | ✅ `entrainement/extraire_variables.py` |
| 6. Entraînement de l'Isolation Forest | ✅ Modèle entraîné et évalué — voir *Résultats* |
| 7. Score de risque avec décroissance | ✅ `entrainement/score_risque.py` — voir *Résultats* |
| 8. Agent Sécurité (lecture `eve.json`, isolement) | ⬜ À faire |
| 9. Intégration avec P4 | ⬜ À faire |

## Résultats de l'entraînement

Entraîné sur 1382 fenêtres normales (4 scénarios combinés : 1 chambre
calme, 3 chambres, 8 chambres actif, sans agents de fond), `contamination=0.02` :

| Scénario | Résultat |
|---|---|
| Faux positifs (jeu normal de test) | 1,7 % |
| `flood_messages` | 2/2 détectées |
| `canal_interdit` | 6/6 détectées |
| `connexions_multiples` | 0/1 — **non détectable avec les variables actuelles** (voir *Limites connues*) |

### Score de risque (tâche 7)

Rejoué sur l'ensemble des fenêtres (normales + attaques), avec décroissance
basée sur le temps réel écoulé (`t_debut_fenetre`), demi-vie 60 s, seuil
alerte 0,5, seuil isolement 0,8 :

| Équipement / scénario | Résultat |
|---|---|
| `flood_messages` | atteint `isolement` (score jusqu'à 1,0) |
| `canal_interdit` | atteint `isolement` (score jusqu'à 1,0) |
| `connexions_multiples` | reste à `normal`, cohérent avec la limite ci-dessus |
| Fenêtres normales isolées à tort | **0** sur 4855, hors rémanence (voir ci-dessous) |

**Rémanence après une attaque confirmée** : une fois le score à 1,0, il lui
faut plusieurs dizaines de secondes pour redescendre sous le seuil
d'isolement (0,8), même une fois l'attaque terminée. Une fenêtre étiquetée
`normal` juste après une attaque peut donc encore apparaître en niveau
`isolement` : c'est le comportement voulu (éviter de lever l'isolement
trop vite), pas un faux positif du modèle. À garder en tête pour la
tâche 8 : l'équipement reste isolé un moment après la fin réelle d'une
attaque, ce qui a un coût à assumer dans le rapport.

## Structure du dossier

```
securite/
├── broker-local/          configuration du broker Mosquitto local (tests, sans TLS)
├── simulateurs/
│   └── flotte.py          lance plusieurs agents simulés (trafic normal conforme au contrat)
├── attaques/              UNIQUEMENT EN LABO ISOLÉ, contre localhost
│   ├── attaque_flood.py
│   ├── attaque_canal_interdit.py
│   ├── attaque_connexions_multiples.py
│   └── attaque_scan_nmap.py
├── entrainement/
│   ├── enregistreur.py          écoute le broker et écrit le trafic dans un CSV
│   ├── verif_csv.py              contrôle rapide d'un enregistrement
│   ├── extraire_variables.py     calcule les variables par équipement et fenêtre de 10 s
│   ├── entrainer_modele.py       entraîne et évalue l'Isolation Forest
│   └── score_risque.py           score de risque avec décroissance (classe ScoreRisque,
│                                 réutilisée par l'Agent Sécurité en production)
├── donnees/               CSV de trafic et journal des attaques (hors Git)
├── modele/                modèle entraîné, joblib (hors Git)
├── tests/                 tests ponctuels (connexion, TLS)
└── requirements.txt
```

`donnees/`, `modele/`, `venv/` et les certificats restent hors de Git (voir
la convention d'architecture du projet : `config/securite.env.example`
committé, `securite.env` ne l'est pas).

## Installation

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Utilisation, dans l'ordre

Toutes les commandes se lancent **depuis `securite/`**, chacune dans son
propre terminal. Vérifier avant toute chose qu'une seule instance de
`flotte.py` tourne à la fois (`Get-Process python`) : deux instances avec
le même nom d'agent se déconnectent l'une l'autre et faussent les données.

### 1. Démarrer le broker local

```powershell
docker run -d --name mosquitto -p 1883:1883 `
  -v "$($PWD.Path)\broker-local\mosquitto.conf:/mosquitto/config/mosquitto.conf" `
  eclipse-mosquitto:2
```

### 2. Simuler du trafic normal

```powershell
python simulateurs\flotte.py --chambres 12,13,14 --chutes-par-heure 3 --duree 1800
```

Options : `--chambres` (liste), `--chutes-par-heure`, `--sans-fond` (sans
verif/comm/supervision/isolement), `--graine` (reproductibilité), `--duree`
(0 = sans fin).

### 3. Enregistrer

```powershell
python entrainement\enregistreur.py --duree 1790 --sortie donnees\mon_fichier.csv --etiquette normal
```

### 4. Vérifier l'enregistrement

```powershell
python entrainement\verif_csv.py donnees\mon_fichier.csv
```

Affiche le nombre de messages, la durée, le débit et la répartition par
agent et par topic — sert à repérer un enregistrement incomplet ou
pollué par un conflit de `client_id`.

### 5. Lancer une attaque (labo isolé uniquement)

```powershell
python attaques\attaque_flood.py --equipement vision_ch12 --rythme 50 --duree 20
```

Chaque script refuse de s'exécuter si `MQTT_HOST` n'est pas `localhost` ou
`127.0.0.1`. Chaque attaque écrit une ligne dans `donnees/attaques.csv`
(type, équipement, heure de début, heure de fin), utilisée ensuite pour
étiqueter automatiquement les fenêtres touchées.

**Point de vigilance** : l'attaque doit être lancée **pendant** la fenêtre
de temps couverte par un enregistreur déjà actif, avec une marge de
quelques secondes avant et après. Si les deux plages de temps ne se
recouvrent pas, aucune fenêtre n'est étiquetée avec cette attaque.

### 6. Extraire les variables par fenêtre de 10 s

```powershell
python entrainement\extraire_variables.py donnees\normal_*.csv --sortie donnees\variables_normal.csv
python entrainement\extraire_variables.py donnees\test_flood2.csv donnees\test_canal2.csv donnees\test_connexions.csv --sortie donnees\variables_attaques.csv
```

Une ligne par équipement et par fenêtre de 10 s : `messages_par_s`,
`taille_moyenne`, `nb_canaux`, `nb_connexions` (voir limite ci-dessous),
`regularite` (écart-type des intervalles entre messages), `label`.

### 7. Entraîner et évaluer

```powershell
python entrainement\entrainer_modele.py --normal donnees\variables_normal.csv --attaques donnees\variables_attaques.csv --contamination 0.02
```

Entraîne uniquement sur des fenêtres `normal`, jamais sur une attaque.
Affiche le taux de faux positifs sur un jeu normal séparé et le taux de
détection par type d'attaque. Sauvegarde dans `modele/isolation_forest.joblib`.

### 8. Score de risque

```powershell
python entrainement\score_risque.py --variables donnees\variables_toutes.csv
```

Rejoue une suite de fenêtres (triées par équipement puis par temps réel,
`t_debut_fenetre`) à travers le modèle puis le score de risque, et affiche
le score maximum atteint par équipement et par label, ainsi que le nombre
de fenêtres normales isolées à tort. Paramètres réglables : `--hausse`,
`--demi-vie-s`, `--seuil-alerte`, `--seuil-isolement`.

**Important** : le score dépend du temps réel écoulé entre deux
observations d'un même équipement, pas d'un numéro de fenêtre : des CSV de
variables extraits séparément (ex. `variables_normal.csv` et
`variables_attaques.csv`) ont chacun leur propre numérotation de fenêtre à
partir de zéro, donc toujours trier/raisonner sur `t_debut_fenetre` pour
combiner plusieurs fichiers, jamais sur `fenetre` seul.

## Limites connues

- **`connexions_multiples` n'est pas détectable avec les variables
  actuelles.** Testé sur un échantillon réel : `messages_par_s`,
  `taille_moyenne`, `nb_canaux` et `regularite` sont identiques à une
  fenêtre normale pendant cette attaque — les reconnexions republient un
  `status` retained, exclu de l'enregistrement, et ne laissent donc aucune
  trace dans les messages comptés. La détection de ce scénario dépend
  entièrement de l'ajout d'une variable `nb_connexions` fonctionnelle, à
  obtenir de P7 (compteurs `$SYS` globaux ou comptage par CN).
- **`nb_connexions` n'est pas renseignée** dans les CSV extraits : elle
  reste à `NaN` et est exclue automatiquement de l'entraînement tant
  qu'aucune valeur n'est disponible.
- **`canal_interdit` n'est que partiellement visible.** L'agent Sécurité
  ne lit que `site/#` et `agents/#` (ses droits ACL) ; les tentatives de
  publication sur `securite/#` ou `supervision/#` ne sont donc pas
  enregistrées directement. Malgré cela, la détection locale est de 6/6
  sur l'échantillon testé, grâce aux deux canaux restés visibles
  (`site/+/chute` d'une autre chambre, `site/+/decision`). Seul le
  compteur de refus que P7 doit publier (`agents/supervision/refus`,
  point encore ouvert) révélerait les tentatives sur les 3 autres canaux.
- **Volume d'entraînement nécessaire plus important qu'il n'y paraît.**
  Un premier essai avec 81 fenêtres seulement donnait un seuil mal calibré
  (une poignée de fenêtres `verif` liées à une chute dominait le seuil et
  masquait même le flood). Avec les 4 scénarios combinés (1382 fenêtres),
  le modèle sépare nettement le trafic normal des attaques testées.
- **Le flood simulé est plus régulier que le trafic normal.** Le script
  envoie les messages à intervalle rigoureusement calculé, ce qui donne
  une `regularite` plus basse qu'en trafic normal (bruit de ±0,1 s) — à
  l'inverse de ce qu'on attendrait d'un flood réel, souvent plus
  irrégulier. Cela n'a pas empêché la détection ici, car l'écart de débit
  (`messages_par_s`) reste de toute façon très marqué.
- **`attaque_connexions_multiples.py` publie sous un `client_id` différent
  à chaque connexion** (`vision_ch12_c0`, `_c1`, ...), ce qui crée des
  équipements fictifs dans les données au lieu de tout attribuer à
  `vision_ch12`. Sans effet sur les résultats (chaque ligne reste à score
  0, cohérent avec la non-détection déjà actée), mais à corriger pour des
  données plus propres : publier `"source": equipement` plutôt que le
  `client_id` de connexion.
- **Rémanence du score après une attaque confirmée.** Avec une demi-vie de
  60 s, un équipement reste au niveau `isolement` plusieurs dizaines de
  secondes après la fin réelle d'une attaque, le temps que le score
  redescende sous le seuil. Voir *Résultats, score de risque*.

## Questions ouvertes auprès de P7 / P4

- Nombre de connexions par équipement : `$SYS` global ou comptage par CN ?
  **Priorité haute** : sans cette variable, `connexions_multiples` reste
  indétectable (confirmé par test, voir *Limites connues*).
- Compteur ou journal des publications refusées par l'ACL, par équipement.
- Seuil précis définissant `connexions_multiples` (actuellement : plus de
  3 connexions du même CN en 10 s, proposition non validée).
- Chemin d'`eve.json` et adresse de l'API d'isolement (P4), nécessaires
  pour la tâche 8.
- Confirmation que l'isolement vise l'adresse de la passerelle edge
  (`10.10.20.10`), qui coupe tous les agents Vision qu'elle héberge.

## Attaques simulées : rappel de sécurité

Les scripts de `attaques/` ne doivent jamais viser autre chose que le
broker local (`localhost`/`127.0.0.1`). Chacun vérifie `MQTT_HOST` au
démarrage et s'arrête si la cible n'est pas locale.