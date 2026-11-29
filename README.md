# Détection de chutes — démarrage complet

Ce dépôt contient le laboratoire Containerlab P4/P5, les agents P1 à P7, le tableau des alertes, la supervision et les notifications Telegram. Sur ce PC Windows, le projet tourne dans Ubuntu/WSL avec Docker Engine natif.

## Démarrage en un clic

1. Démarre Ubuntu/WSL et vérifie que Docker Engine natif répond. Docker Desktop ne doit pas fournir le moteur à la distribution Ubuntu, car Containerlab doit créer les liens réseau dans le même moteur.
2. Vérifie que la caméra est disponible dans Ubuntu avec `ls /dev/video*`. Si tu utilises une vidéo, modifie `config/project.env` comme décrit plus bas.
3. Double-clique sur **`RUN_THIS_PROJECT.bat`** à la racine du dépôt. Au premier démarrage, il crée `config/project.env` avec les réglages par défaut, puis déploie le réseau, prépare les certificats P5, construit et démarre P1–P7.
4. Garde Docker et Ubuntu ouverts pendant l’utilisation. Le démarrage peut prendre quelques minutes la première fois, le temps de construire les images.

Le lanceur ne remplace pas tes fichiers de configuration secrets. Si un fichier requis manque, il s’arrête et indique son chemin. Les valeurs locales restent ignorées par Git.

## Interfaces

| Interface | Adresse locale |
|---|---|
| Tableau des alertes P6 | <http://localhost:18080> |
| Image caméra et points du corps de P1 | <http://localhost:18080/vision> |
| Grafana P7 | <http://localhost:13000> |
| Prometheus P7 | <http://localhost:19090> |

Le tableau de bord et la vue caméra sont accessibles uniquement depuis la machine locale selon les ports publiés par le labo.

## Configuration initiale

### Fichiers locaux requis

Le dépôt fournit des exemples, mais les fichiers locaux peuvent contenir des jetons et paramètres propres à ton installation. Ils ne doivent pas être envoyés dans Git.

- `config/common.env` : paramètres MQTT communs. Le fichier est déjà fourni dans ce dépôt local.
- `config/securite.env` : configuration de P3. Exemple : `config/securite.env.example`.
- `config/isolement.env` : configuration de P4. Exemple : `config/isolement.env.example`.
- `supervision/.env` : identifiants locaux de Grafana.
- `config/telegram.env` : facultatif. Le lanceur le crée depuis `config/telegram.env.example` s’il est absent.

Ne colle jamais de jeton ou de secret dans le chat, et ne committe pas ces fichiers. Vérifie avant un commit avec `git status --short`.

### P1 avec caméra ou vidéo

Le mode par défaut est `VISION_MODE=camera`, avec `/dev/video0`. La caméra doit être visible dans Ubuntu/WSL avant le démarrage. Si elle est inaccessible, le lanceur s’arrête au lieu de déclarer P1 opérationnel.

Pour utiliser un fichier vidéo, ouvre `config/project.env` dans un éditeur et configure les lignes suivantes :

```dotenv
VISION_MODE=video
VISION_VIDEO_PATH="/mnt/c/Users/ons sassi/Videos/demo.mp4"
VISION_VIDEO_REPEAT_COUNT=6
```

Le chemin doit exister et être lisible depuis Ubuntu/WSL. Pour revenir à la caméra, remets `VISION_MODE=camera`. Le fichier vidéo de test est lu six fois par défaut.

### Notifications Telegram

1. Dans Telegram, crée le bot avec [@BotFather](https://t.me/BotFather).
2. Enregistre le jeton directement dans `config/telegram.env`, dans `TELEGRAM_BOT_TOKEN`. Ne l’envoie à personne.
3. Ouvre le bot `https://t.me/GL3detectionchutebot` depuis chaque compte destinataire et envoie `/start`.
4. Depuis la racine du dépôt, récupère les identifiants de conversations sans afficher le jeton :

   ```bash
   python comm/telegram_chat_id.py
   ```

5. Ajoute les identifiants autorisés, séparés par des virgules, dans `TELEGRAM_CHAT_IDS` de `config/telegram.env`.
6. Lance `RUN_THIS_PROJECT.bat`. P6 lit cette configuration au démarrage. Une alerte confirmée est envoyée aux conversations autorisées; le bouton « Fausse alerte » permet de la signaler à P2.

Telegram fonctionne en HTTPS sortant avec long polling. Ce projet n’a pas besoin de tunnel ngrok ni de webhook public Telegram.

## Arrêt et reprise

Double-clique sur **`STOP_PROJECT.bat`** pour arrêter les agents et détruire les nœuds Containerlab. Le moteur Docker global reste allumé et les volumes Docker persistants sont conservés. Pour relancer plus tard, double-clique à nouveau sur `RUN_THIS_PROJECT.bat`.

Le script de déploiement réconcilie la topologie existante au lieu d’exécuter une destruction forcée à chaque démarrage. Il vérifie aussi les interfaces réseau avant de continuer.

## Dépannage

### Docker ne répond pas ou le mauvais moteur est utilisé

Dans PowerShell, démarre le service Docker natif de WSL puis vérifie le moteur depuis Ubuntu :

```powershell
wsl -d Ubuntu -u root -- service docker start
wsl -d Ubuntu -u root -- docker info --format '{{.OperatingSystem}}'
```

La sortie doit désigner le moteur Linux/Ubuntu, pas Docker Desktop. Si Docker Desktop est configuré pour intégrer Docker dans Ubuntu, désactive cette intégration pour cette distribution et réessaie.

### Voir les états et les journaux

Dans Ubuntu/WSL :

```bash
docker ps
docker logs --tail 80 gl3-agent-vision
docker logs --tail 80 gl3-agent-comm
docker logs --tail 80 gl3-agent-securite
docker logs --tail 80 gl3-agent-isolement
docker logs --tail 80 gl3-agent-supervision
```

Le lanceur refuse de continuer si la caméra configurée n’existe pas, si Docker Desktop est le moteur Containerlab, si les configurations P3/P4 ou Grafana manquent, ou si P6 ne démarre pas.

### Commandes manuelles

Les commandes suivantes sont à exécuter depuis la racine du dépôt Ubuntu/WSL. La caméra est utilisée par défaut :

```bash
bash scripts/run-project.sh
bash scripts/stop-project.sh
```

Le Compose de l’application est `reseau/containerlab/docker-compose.agents.yml`, sous le projet `gl3-p5-agents`. Évite d’utiliser un ancien Compose présent dans `comm/` pour le laboratoire intégré.

## Architecture et sécurité du labo

- P1 Vision partage le namespace réseau du nœud `clab-gl3-edge`.
- P2 à P7 partagent celui de `clab-gl3-supervision`.
- P5 fournit le réseau, le broker MQTT TLS/mTLS, WireGuard et HAProxy.
- P3/P4 peuvent appliquer une quarantaine réelle dans le laboratoire selon leurs fichiers locaux. Un scénario d’isolement peut couper la passerelle P1; vérifie la quarantaine et restaure-la après un essai.
- Les essais d’attaque doivent rester dans le laboratoire Containerlab, jamais sur le réseau extérieur.

Pour la topologie détaillée, les VLAN, les flux autorisés et les tests réseau, consulte [`reseau/README.md`](reseau/README.md) et [`reseau/containerlab/INTEGRATION_AGENTS_P5.md`](reseau/containerlab/INTEGRATION_AGENTS_P5.md).
