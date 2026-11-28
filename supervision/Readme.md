# P7 — Supervision

Cette partie ajoute l’agent Supervision, les métriques Prometheus et un tableau Grafana. Elle s’appuie sur `Agent_skeleton/base_agent.py` et sur le contrat MQTT v1.0.

## Ce qui est surveillé

- Les heartbeats et statuts `agents/+/heartbeat` et `agents/+/status`.
- Un agent est déclaré en panne après 15 secondes sans heartbeat (3 intervalles de 5 secondes). Un Last Will `hors_ligne` déclenche aussi une alerte technique.
- L’agent publie `supervision/alerte_technique` une seule fois par épisode de panne. Le retour d’un heartbeat réarme l’alerte.
- Les décisions permettent de mesurer le délai entre `t_detection` et l’horodatage de la décision.
- Les métriques Prometheus sont exposées sur le port 8000. Le tableau affiche l’état, les heartbeats manqués, la latence de vérification et les compteurs d’alertes.

## Démarrer la supervision

Le broker doit déjà tourner sur le réseau Docker `gl3_net`. Crée un mot de passe Grafana local : copie `.env.example` vers `.env`, puis remplace la valeur. `.env` est ignoré par Git.

Depuis le dossier `supervision/` :

```bash
docker compose --env-file .env up --build -d
```

- Grafana : <http://localhost:3000>
- Prometheus : <http://localhost:9090>
- Métriques brutes de P7 : <http://localhost:8000/metrics>

La première connexion Grafana utilise l’utilisateur `admin` et le mot de passe choisi dans `.env`. Les tableaux sont provisionnés automatiquement sous le dossier `GL3`.

## Certificats des agents

Le compose de supervision ne monte que `ca.crt`, `supervision.crt` et `supervision.key`. Pour les autres personnes, transmettre individuellement leur certificat et leur clé privée par un canal sûr, avec le certificat public `ca.crt`. Ne jamais envoyer `ca.key` et ne jamais ajouter de clé privée à Git. Chaque conteneur doit monter uniquement sa propre paire et régler `TLS_CERT` / `TLS_KEY` vers ces fichiers.

Les chambres Vision sont listées explicitement lors de la génération des ACL : `python broker/generate_acl.py --vision-rooms 12,13`. Remplacer ces numéros par la liste réelle de l’équipe. Le dépôt n’inclut actuellement que `vision_ch12`.

## Validation par l’équipe

Chaque responsable relit la section qui lui est attribuée dans `CONTRAT_MQTT.md` et coche la colonne « Validé » après accord. La v1.0 reste en version de travail tant que P1 à P6 n’ont pas répondu. Le tableau de suivi est à la section 9 du contrat.

La latence de notification soignant (`t_notification`) sera affichable après intégration de P6; pour l’instant, le tableau mesure la latence détection → décision à partir des messages du contrat.
