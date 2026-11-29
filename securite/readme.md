# P3 - Agent de sécurité

## Fonctionnement

`agent_securite.py` conserve les contrôles explicables et charge l’Isolation Forest `modele/isolation_forest.joblib` au démarrage. Il observe `site/#` et `agents/#`, vérifie les champs MQTT communs, la cohérence source/topic et la taille des messages, et détecte les floods. Le topic `site/{chambre}/notification` publié par `comm` fait partie des topics autorisés.

Toutes les 10 secondes, le modèle calcule les variables par source (`messages_par_s`, `taille_moyenne`, `nb_canaux`, `regularite`). Les messages `status` retained sont exclus, comme dans l’extracteur des captures. Le modèle ne publie pas une alerte sur une anomalie isolée : chaque fenêtre anormale augmente un score de risque, qui décroît avec une demi-vie de 60 secondes. Les seuils par défaut sont 0,5 pour l’alerte et 0,8 pour l’isolement. Les reconnexions rapides sont comptées séparément à partir du journal Mosquitto : seuils par défaut de 5 et 20 connexions sur 10 secondes.

L’isolement automatique reste désactivé par défaut (`AUTORISER_ISOLEMENT=0`). Les seuils de flood et de reconnexion qui marquent un niveau `isolement` ne transmettent aucun ordre tant que cette option reste désactivée. P4 vérifie ensuite que l’équipement figure dans son inventaire. Une isolation de la passerelle `10.10.20.10` peut couper tous les agents Vision hébergés dessus.

Les ordres MQTT sont publiés sur `securite/isolement`. Si le broker est indisponible, P3 peut appeler la route `/isoler` de l’API P4 lorsque `ISOLEMENT_API_URL` et `ISOLEMENT_API_TOKEN` sont configurés. Le score transmis est un indice de risque heuristique, pas une probabilité calibrée.

## Evaluation actuelle

Le modèle a été réentraîné avec séparation par capture : `normal_1ch_calme`, `normal_8ch_actif` et `normal_sans_fond` pour l’entraînement, puis `normal_3ch` comme capture normale tenue à l’écart. Sur ce holdout, 22 fenêtres sur 1 240 ont été classées comme anomalies (1,77 %). Sur les captures d’attaque utilisables, 7/7 fenêtres `canal_interdit` et 2/2 fenêtres `flood_messages` ont été détectées. Ces effectifs sont petits et ne démontrent pas les performances en production.

La capture `connexions_multiples` n’est pas évaluable par le modèle : sa variable `regularite` est absente dans la seule fenêtre d’attaque exploitable. P3 compte désormais les connexions authentifiées depuis les logs Mosquitto pour traiter ce cas séparément. Il faudra encore valider cette règle avec une capture de broker représentative. Les scans de ports dépendent de Suricata ; l’équipement est résolu depuis l’IP de destination et l’inventaire P4.

Le rapport reproductible se trouve dans `modele/rapport_validation.json`. Le modèle est chargé par le Dockerfile dans `/app/modele/isolation_forest.joblib`. Si le fichier manque ou contient des variables non observables en direct, P3 consigne un avertissement et continue avec ses règles explicables. `SECURITE_MODELE_ACTIF=0` désactive volontairement le modèle.

## Réentraîner et reproduire

L’extracteur garde le nom de chaque capture dans une colonne `scenario`. L’entraîneur exige cette colonne et réserve des captures entières à la validation afin d’éviter de répartir des fenêtres voisines entre entraînement et test.

Depuis la racine du dépôt :

```powershell
python securite/entrainement/extraire_variables.py securite/donnees/normal_1ch_calme.csv securite/donnees/normal_3ch.csv securite/donnees/normal_8ch_actif.csv securite/donnees/normal_sans_fond.csv --attaques securite/donnees/attaques.csv --sortie securite/donnees/variables_normal_grouped.csv
python securite/entrainement/extraire_variables.py securite/donnees/test_canal.csv securite/donnees/test_canal2.csv securite/donnees/test_connexions.csv securite/donnees/test_flood.csv securite/donnees/test_flood2.csv --attaques securite/donnees/attaques.csv --sortie securite/donnees/variables_attaques_grouped.csv
python securite/entrainement/entrainer_modele.py --normal securite/donnees/variables_normal_grouped.csv --attaques securite/donnees/variables_attaques_grouped.csv --contamination 0.02 --sortie-dir securite/modele
```

Le CSV normal doit avoir au moins deux captures et 20 fenêtres exploitables. Toute attaque dont les variables requises sont absentes est rapportée comme non évaluable, plutôt que comptée comme détectée ou ignorée silencieusement. Pour ajouter `nb_connexions` au modèle, il faudra d’abord l’enregistrer réellement dans les CSV ; les captures actuelles contiennent cette colonne vide.

## Déploiement

1. Copier `config/securite.env.example` vers `config/securite.env` et vérifier les chemins des certificats, le broker et le jeton P4.
2. Vérifier l’ACL `securite`, l’inventaire P4 et le réseau Docker `gl3_net`.
3. Depuis `securite/`, lancer `docker compose up --build -d`.

Le conteneur monte les certificats, l’inventaire et les journaux Mosquitto/Suricata en lecture seule. Il ne monte pas le socket Docker. Le compte P3 doit pouvoir lire les journaux montés.
