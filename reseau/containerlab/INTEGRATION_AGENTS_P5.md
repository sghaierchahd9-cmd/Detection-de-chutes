# Intégrer les agents au réseau P5 Containerlab

Ce profil connecte les agents au vrai plan de données P5 sans les placer sur `gl3_net` : P1 partage le namespace du nœud `edge` et emprunte son tunnel WireGuard vers `10.10.30.10`; P2, P3, P4, P6 et P7 partagent le namespace du nœud `supervision` (`10.10.30.40`). Le labo Containerlab doit déjà être démarré.

Les brokers Containerlab utilisent la CA de test P5 sous `reseau/haproxy/certs`. Elle est différente de la CA de développement sous `certs/`. Le profil utilise des certificats clients P5 séparés, portant les CN du contrat. Il ne monte jamais la clé privée de la CA dans les agents.

## Préparer les certificats clients P5

Depuis Ubuntu/WSL, à la racine du dépôt :

```bash
bash reseau/haproxy/scripts/generer_certificats_agents.sh
```

Le script crée les paires clients sous `reseau/haproxy/certs/agents/`, dossier ignoré par Git. Il nécessite la CA de test créée par `reseau/haproxy/scripts/certs_dev.sh` et refuse de remplacer une paire incomplète.

## Fournir la source vidéo P1

Le service Vision est dans le profil Compose `vision`, car le nœud `edge` Containerlab n’a pas automatiquement accès à la caméra physique de l’hôte. Le LSTM PyTorch et MediaPipe Pose s’exécutent sur CPU. Choisir une des sources :

- Caméra Linux disponible dans Ubuntu : ajouter `-f docker-compose.agents-camera.yml` et, si besoin, définir `VISION_CAMERA_DEVICE` (par défaut `/dev/video0`).
- Fichier vidéo : définir `VISION_VIDEO_PATH` avec un chemin visible depuis Ubuntu/WSL et ajouter `-f docker-compose.agents-video.yml`.
- Le lanceur général lit les fichiers vidéo six fois par défaut, puis P1 s'arrête. Modifier `VISION_VIDEO_REPEAT_COUNT` pour choisir un autre nombre de passages.
- Source réseau compatible OpenCV : définir `VISION_VIDEO_SOURCE` avec son URI.

Sans source vidéo accessible, P1 ne peut pas démarrer correctement.

## Vérifier puis démarrer les agents

Depuis Ubuntu/WSL, dans `reseau/containerlab/` :

```bash
docker compose -p gl3-p5-agents -f docker-compose.agents.yml config --quiet
docker compose --profile vision -p gl3-p5-agents -f docker-compose.agents.yml -f docker-compose.agents-camera.yml up --build -d
```

Pour une vidéo, remplace le fichier override caméra par `docker-compose.agents-video.yml` et exporte `VISION_VIDEO_PATH` avant la commande. Pour une caméra USB indisponible, utilise une source vidéo ou RTSP accessible depuis le conteneur.

P1 utilise `10.10.30.10:8883` à travers WireGuard. P2 à P7 utilisent la même VIP depuis le VLAN 30. Le tableau soignant est accessible depuis le VLAN Admin à `http://10.10.30.40:8080`; Grafana reste à `http://10.10.30.40:3000`.

Dans ce profil P5, P4 utilise l'exécuteur réel `docker` : il peut appliquer la quarantaine nftables et déplacer un port du switch au VLAN 99. P3 conserve `AUTORISER_ISOLEMENT=0`, donc aucune demande automatique n'est envoyée. Le compose accepte `P4_EXECUTEUR=dryrun` pour revenir temporairement au mode simulé.

Pour arrêter uniquement les conteneurs applicatifs, sans détruire P5 :

```bash
docker compose --profile vision -p gl3-p5-agents -f docker-compose.agents.yml down
```

Arrêter les agents avant de détruire ou redéployer Containerlab : ils partagent les namespaces réseau de `clab-gl3-edge` et `clab-gl3-supervision`.
