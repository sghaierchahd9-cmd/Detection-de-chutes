# P7 — Supervision

Ce guide correspond au service `supervision-agent` du Compose intégré (`gl3-agent-supervision`). Il reçoit les événements des autres agents via le broker P5, expose ses métriques à Prometheus, et alimente les tableaux Grafana. Pour un clone neuf et le démarrage de tous les composants, suivre le [guide général](../README.md).

Cette partie ajoute l’agent Supervision, les métriques Prometheus et un tableau Grafana. Elle s’appuie sur `Agent_skeleton/base_agent.py` et sur le contrat MQTT v1.0.

## Ce qui est surveillé

- Les heartbeats et statuts `agents/+/heartbeat` et `agents/+/status`.
- Un agent est déclaré en panne après 15 secondes sans heartbeat (3 intervalles de 5 secondes). Un Last Will `hors_ligne` déclenche aussi une alerte technique.
- L’agent publie `supervision/alerte_technique` une seule fois par épisode de panne. Le retour d’un heartbeat réarme l’alerte.
- Les décisions permettent de mesurer le délai entre `t_detection` et l’horodatage de la décision.
- Les résultats P4 sur `agents/isolement/resultat` sont comptés par action (`isoler` / `lever`) et résultat (`ok` / `refuse` / `erreur`), puis affichés dans Grafana.
- Les métriques Prometheus sont exposées sur le port 8000. Le tableau affiche l’état, les heartbeats manqués, les latences de vérification et de notification, les résultats d’isolement P4 et les compteurs d’alertes.

## Démarrage intégré et dépannage

Dans le profil Containerlab du projet, P7 partage l'espace réseau du nœud `clab-gl3-supervision`, consomme les certificats P5 générés localement et lit `config/common.env`. Le lanceur général démarre aussi Prometheus et Grafana ; ne pas lancer en parallèle le Compose autonome de ce dossier.

- Grafana local : <http://localhost:13000>
- Prometheus local : <http://localhost:19090>
- Métriques P7 : port 8000 dans le namespace supervision, collectées par Prometheus.
- État et journaux : `docker ps --filter name=gl3-agent-supervision` et `docker logs --tail 100 gl3-agent-supervision` depuis Ubuntu/WSL.

Les valeurs techniques de détection de panne s'appuient sur les heartbeats : un agent sans heartbeat au-delà de trois intervalles (15 secondes par défaut) est marqué hors ligne. Les compteurs Prometheus sont cumulatifs depuis le dernier démarrage ; un redémarrage de P7 réinitialise les compteurs mémoire.

## Démarrer la supervision

Le broker doit déjà tourner sur le réseau Docker `gl3_net`. P7 reprend `MQTT_HOST` depuis `config/common.env` : utilise `mosquitto` avec le broker autonome ou `10.10.30.10` avec la haute disponibilité P5. Le nom ou l’adresse doit correspondre au certificat serveur. Crée un mot de passe Grafana local : copie `.env.example` vers `.env`, puis remplace la valeur. `.env` est ignoré par Git.

Depuis le dossier `supervision/` :

```bash
docker compose --env-file .env up --build -d
```

Pour rattacher P7 au Containerlab P5 déjà démarré, utiliser le profil partagé décrit dans [`reseau/containerlab/INTEGRATION_AGENTS_P5.md`](../reseau/containerlab/INTEGRATION_AGENTS_P5.md).

- Grafana : <http://localhost:3000>
- Prometheus : <http://localhost:9090>
- Métriques brutes de P7 : <http://localhost:8000/metrics>

La première connexion Grafana utilise l’utilisateur `admin` et le mot de passe choisi dans `.env`. Les tableaux sont provisionnés automatiquement sous le dossier `GL3`.

## Certificats des agents

Le compose de supervision ne monte que `ca.crt`, `supervision.crt` et `supervision.key`. Pour les autres personnes, transmettre individuellement leur certificat et leur clé privée par un canal sûr, avec le certificat public `ca.crt`. Ne jamais envoyer `ca.key` et ne jamais ajouter de clé privée à Git. Chaque conteneur doit monter uniquement sa propre paire et régler `TLS_CERT` / `TLS_KEY` vers ces fichiers.

Les chambres Vision sont listées explicitement lors de la génération des ACL : `python broker/generate_acl.py --vision-rooms 12,13`. Remplacer ces numéros par la liste réelle de l’équipe. Le dépôt n’inclut actuellement que `vision_ch12`.

## Validation par l’équipe

Chaque responsable relit la section qui lui est attribuée dans `CONTRAT_MQTT.md` et coche la colonne « Validé » après accord. La v1.0 reste en version de travail tant que P1 à P6 n’ont pas répondu. Le tableau de suivi est à la section 9 du contrat.

P6 publie `site/{chambre}/notification` au premier affichage de l’alerte et fournit `t_decision` / `t_notification`. L’agent de supervision observe ces horodatages dans `gl3_notification_latency_seconds`; Grafana affiche les quantiles p50 et p95 du délai décision → notification. La mesure suppose que le tableau de bord P6 est ouvert pour afficher l’alerte.
