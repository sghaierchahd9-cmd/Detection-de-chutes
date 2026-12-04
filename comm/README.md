# P6 — Communication soignant

P6 est l'agent qui conserve et présente les alertes confirmées, notifie les contacts Telegram autorisés et transmet les signalements de fausse alerte à P2. Pour l'installation complète depuis Git, préparer les variables décrites dans le [guide général](../README.md), puis lancer le projet avec `RUN_THIS_PROJECT.bat` ou `bash scripts/run-project.sh` depuis la racine.

P6 reçoit les décisions de P2 sur `site/+/decision`. Les alertes `alerte_confirmee` sont conservées dans SQLite et présentées en direct dans un tableau de bord web local. Les décisions `alerte_rejetee` ne déclenchent aucune notification.

Le tableau de bord permet d’acquitter une alerte ou de la signaler comme fausse. Dans ce dernier cas, P6 publie le message contractuel sur `site/{chambre}/annulation` pour que P2 arrête les relances. Lors du premier affichage, P6 enregistre `t_notification` et publie `site/{chambre}/notification`; P7 mesure le délai décision → affichage dans Grafana.

## Démarrage

Prérequis : le réseau Docker `gl3_net`, le broker TLS/mTLS et les certificats `ca.crt`, `comm.crt`, `comm.key` doivent exister. Le broker doit accepter le certificat client `comm` via son ACL. Le service utilise les paramètres MQTT de `config/common.env` et se connecte uniquement au port 8883.

Depuis `comm/` :

```bash
docker compose up --build -d
```

Ouvrir <http://localhost:8080>. L’interface est publiée uniquement sur la boucle locale de la machine hôte. Les données et horodatages sont conservés dans le volume Docker `comm-data`.

Pour utiliser le broker et le réseau P5 Containerlab actifs, suivre le profil intégré décrit dans [`reseau/containerlab/INTEGRATION_AGENTS_P5.md`](../reseau/containerlab/INTEGRATION_AGENTS_P5.md). Dans ce profil, l’interface est à `http://10.10.30.40:8080` depuis le VLAN Admin.

Dans le profil général recommandé, l'accès local passe par le proxy du labo : tableau à `http://localhost:18080` et vue P1 à `http://localhost:18080/vision`. L'agent s'appelle `gl3-agent-comm`; consulter ses journaux avec `docker logs --tail 100 gl3-agent-comm` dans Ubuntu/WSL.

## Notifications Telegram

P6 peut envoyer les alertes confirmées aux conversations Telegram configurées. Chaque message contient un bouton « Fausse alerte » ; son action est validée pour la conversation destinataire puis transmise à P2.

1. Créer un bot avec [@BotFather](https://t.me/BotFather) et copier son jeton directement dans `config/telegram.env` sous `TELEGRAM_BOT_TOKEN`. Ne pas le publier ni le coller dans le chat.
2. Depuis chaque compte destinataire, ouvrir le bot et lui envoyer `/start`. Exécuter `python comm/telegram_chat_id.py` depuis la racine du dépôt pour afficher uniquement les identifiants numériques reçus, sans afficher le jeton. Renseigner les conversations autorisées, séparées par des virgules, dans `TELEGRAM_CHAT_IDS` de ce même fichier. Les conversations privées sont recommandées.
3. Reconstruire uniquement P6 avec le profil Containerlab. Le fichier `config/telegram.env` est ignoré par Git.

P6 utilise l’API Bot Telegram en HTTPS et récupère les clics du bouton par long polling (`getUpdates`). Aucun callback HTTPS public, port entrant ou tunnel ngrok n’est requis. Si un webhook Telegram a déjà été défini pour ce bot, il faut le supprimer dans la configuration du bot avant d’utiliser le long polling : Telegram ne permet pas d’utiliser simultanément ces deux modes. Les identifiants de conversation sont une liste d’autorisation ; un clic provenant d’une conversation non configurée est ignoré. Voir la [documentation officielle Bot API](https://core.telegram.org/bots/api) sur [`sendMessage`](https://core.telegram.org/bots/api#sendmessage), [`getUpdates`](https://core.telegram.org/bots/api#getupdates) et les [boutons inline](https://core.telegram.org/bots/features#inline-keyboards).

## Limites de cette première version

- Le tableau est une interface locale de démonstration; il faut le garder ouvert pour voir les alertes en direct. Il ne remplace pas une notification mobile ou un dispositif d’appel infirmier.
- `t_notification` correspond au moment où le navigateur affiche l’alerte et le confirme à P6. Le délai dépend donc de la connexion et de l’onglet du tableau de bord.
- L’interface n’a pas encore d’authentification utilisateur. Elle est limitée à `127.0.0.1`; ne pas la publier sur un réseau partagé avant d’ajouter une authentification.
- Le tableau de bord local et le broker doivent rester disponibles pour que l’acquittement ou l’annulation soient transmis.
