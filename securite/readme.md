# P3 — Agent de sécurité

## Fonctionnement

`agent_securite.py` s'abonne à `site/#` et `agents/#`, conformément aux ACL du broker. Il inspecte les messages JSON décodés par `BaseAgent` et signale :

- les messages dont les champs communs du contrat sont absents ou invalides ;
- une incohérence entre l'agent indiqué dans `source` et le topic utilisé ;
- les charges utiles estimées au-dessus de 4 096 octets ;
- un volume d'au moins 10 messages par source sur une fenêtre de 10 secondes.

Sur les trois captures etiquetees normales, le maximum par source sur une fenetre glissante de 10 secondes est de 4 messages. Le seuil d'alerte reste provisoirement a 10 (marge observee de 2,5 fois). Ce seuil ne garantit pas un faible taux de faux positifs pour d'autres durees ou profils. Le seuil d'isolement de 50 n'a pas ete valide sur des donnees d'attaque. Il faudra recalibrer les deux seuils apres une capture de labo assez longue couvrant du trafic normal et des attaques annotees. Un ordre d'isolement n'est envisage qu'a partir de 50 messages sur cette fenetre, sur un topic coherent avec la source et pour un equipement present dans l'inventaire P4. Les alertes simples ne declenchent pas d'isolement.

Les alertes partent sur `securite/alerte`. L'ordre P4 utilise `securite/isolement`. Le score publié est un indice heuristique de sévérité, pas une probabilité calibrée.

## Garde-fous d'isolement

L'émission des ordres est désactivée par défaut. Pour l'activer après validation dans le labo, définir `AUTORISER_ISOLEMENT=1` dans `config/securite.env`. P4 utilise `EXECUTEUR=dryrun` par défaut ; le choix d'un exécuteur réseau actif doit être fait séparément par son responsable.

Si le broker est indisponible, P3 peut appeler l'API de secours P4 lorsque `ISOLEMENT_API_URL` et `ISOLEMENT_API_TOKEN` sont configurés. Le jeton doit correspondre à celui de `config/isolement.env`.

## Déploiement

1. Générer les certificats si nécessaire avec `python broker/generate_certs.py`.
2. Copier `config/securite.env.example` vers `config/securite.env`, puis régler le broker et le jeton API.
3. Vérifier que l'ACL générée contient bien le compte `securite` et que le réseau Docker `gl3_net` existe.
4. Depuis `securite/`, lancer `docker compose up --build -d`.

Le conteneur P3 monte les certificats et le registre P4 en lecture seule, ainsi que les journaux Mosquitto et Suricata en lecture seule. Il ne monte jamais le socket Docker.

## Limites des données disponibles

Le script `entrainement/etiqueter_evenements.py` assemble les captures et le journal `attaques.csv` dans `donnees/evenements_etiquetes.csv`. Il n'étiquette une attaque que si l'heure et la source correspondent à un intervalle consigné ; les autres lignes de test restent `non_etiquete`. Le jeu dérivé contient actuellement 2 231 lignes `normal`, 11 `canal_interdit`, 684 `non_etiquete` et aucune observation `flood_messages` correspondante : la capture `test_flood.csv` s'arrête avant l'intervalle de flood enregistré. Les 11 positifs ne suffisent pas pour entraîner ou valider un modèle de façon fiable. L'agent applique donc des règles explicables et ne prétend pas être un modèle entraîné. Pour enrichir les données, il faudra enregistrer une nouvelle capture pendant les simulations autorisées en labo isolé.

P3 lit aussi, en lecture seule, les journaux Mosquitto et le fichier `eve.json` de Suricata. Les refus de publication visibles dans les journaux Mosquitto et les événements `alert` de Suricata deviennent des messages `securite/alerte`. Avec `use_identity_as_username true`, l'identité présentée par le client TLS est reprise comme nom d'utilisateur Mosquitto ; le contenu exact du journal dépend de la version/configuration du broker. Le parseur conserve donc l'extrait et marque les champs client/topic inconnus quand ils ne sont pas présents.

Les configurations HA et containerlab écrivent les journaux broker dans `reseau/containerlab/logs/mosquitto/`. Le broker autonome écrit dans `reseau/containerlab/logs/mosquitto/solo/`. P3 monte ces journaux et `reseau/containerlab/logs/suricata/` en lecture seule. Suricata doit être démarré avec sa sortie `eve.json` à cet emplacement. À son démarrage, P3 se place à la fin des fichiers existants et ne traite que les nouvelles lignes, puis reprend après rotation/troncature.
