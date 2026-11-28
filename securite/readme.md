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
| 6. Entraînement de l'Isolation Forest | 🔶 En cours — voir *Limites connues* |
| 7. Score de risque avec décroissance | ⬜ À faire |
| 8. Agent Sécurité (lecture `eve.json`, isolement) | ⬜ À faire |
| 9. Intégration avec P4 | ⬜ À faire |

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
│   └── entrainer_modele.py       entraîne et évalue l'Isolation Forest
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

## Limites connues

- **`nb_connexions` n'est pas renseignée.** Elle dépend d'une source que
  P7 doit encore fournir (compteurs `$SYS` globaux ou comptage par CN).
  La colonne reste à `NaN` et est exclue automatiquement de
  l'entraînement tant qu'elle est vide.
- **`canal_interdit` n'est que partiellement visible.** L'agent Sécurité
  ne lit que `site/#` et `agents/#` (ses droits ACL) ; les tentatives de
  publication sur `securite/#` ou `supervision/#` ne sont donc pas
  enregistrées directement. Seul le compteur de refus que P7 doit publier
  (`agents/supervision/refus`, point encore ouvert) pourrait révéler ces
  tentatives.
- **`connexions_multiples` n'est détectée qu'indirectement**, via la
  répétition anormale de messages `status`, en l'absence d'un vrai compteur
  de connexions par équipement.
- **Volume d'entraînement actuellement faible.** Avec quelques dizaines de
  fenêtres par scénario, l'Isolation Forest calibre mal son seuil
  (`contamination`) : un flood à 50 messages/s, pourtant trois chambres
  (`5a` fois) plus actif que la normale, n'est pas toujours détecté. Les 4
  scénarios normaux doivent être combinés (`variables_normal.csv` complet,
  pas un seul scénario) et la durée d'enregistrement allongée si besoin.
- **Les variables `taille_moyenne` et `nb_canaux` n'apportent rien pour le
  flood** (le message et le canal restent identiques au trafic normal) :
  seule `messages_par_s` porte le signal pour ce scénario, ce qui dilue
  la détection quand les 4 variables pèsent à égalité dans le modèle.
- **Le flood simulé est trop régulier.** Le script envoie les messages à
  intervalle rigoureusement calculé, ce qui donne une `regularite` plus
  basse que le trafic normal (qui a un bruit de ±0,1 s) — à l'inverse de
  ce qu'on attendrait d'un flood réel, souvent plus irrégulier.

## Questions ouvertes auprès de P7 / P4

- Nombre de connexions par équipement : `$SYS` global ou comptage par CN ?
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