# Broker MQTT (Mosquitto) – Projet GL3 « Détection de chutes »

**Responsable :** P6 (Backend)
**Statut :** configuration de **développement**, sans chiffrement ni authentification.
P7 ajoutera TLS/mTLS, les ACL et le port 8883 (voir « Limites et suite »).
**Contrat de référence :** `CONTRAT_MQTT.md` (v1.0, à valider puis figer par P7).

## À quoi sert ce dossier

Il fournit un broker Mosquitto prêt à lancer dans Docker, identique sur tous les PC de l'équipe.
Chaque agent (Vision, Vérification, Sécurité, Communication, Supervision) y publie et s'y abonne.

## Prérequis

- Docker installé **et lancé** (Docker Desktop sous Windows/macOS, Docker Engine sous Linux).
- Vérification : `docker --version` et `docker compose version`.

## Structure

```
broker/
├── docker-compose.yml
├── README.md
├── .gitignore                 # mosquitto/data/ et mosquitto/certs/
└── mosquitto/
    ├── config/mosquitto.conf  # configuration du broker
    ├── data/                  # persistance (messages retained), non versionné
    └── certs/                 # certificats fournis par P7, non versionné
```

## Démarrage rapide

Depuis le dossier qui contient `docker-compose.yml` :

```bash
docker compose up -d        # démarre le broker en arrière-plan
docker compose ps           # l'état doit être "running" (puis "healthy")
docker compose logs -f      # logs en direct (Ctrl+C pour quitter)
```

Dans les logs, chercher : `Opening ipv4 listen socket on port 1883`.

Arrêt : `docker compose down` (les données de `mosquitto/data/` sont conservées).
Après modification de `mosquitto.conf` : `docker compose restart mosquitto`.

> **Erreur « no configuration file provided: not found » :** la commande n'est pas lancée
> dans le dossier du `docker-compose.yml`. Faire `cd` vers ce dossier, ou utiliser
> `docker compose -f chemin/vers/docker-compose.yml up -d`.

## Tester le broker

Ouvrir un shell dans le conteneur (même commande sur tous les systèmes) :

```bash
docker exec -it mosquitto sh
```

Puis, dans ce shell, utiliser **deux terminaux** :

```bash
# Terminal 1 : écouter site, agents et sécurité
mosquitto_sub -v -q 1 -t "site/#" -t "agents/#" -t "securite/#"

# Terminal 2 : publier un message d'essai (QoS 1)
mosquitto_pub -q 1 -t "site/chambre12/decision" -m '{"test":1}'

# Message retained : un abonné qui arrive après le reçoit quand même
mosquitto_pub -q 1 -r -t "agents/comm/status" -m '{"source":"comm","etat":"en_ligne"}'
mosquitto_sub -t "agents/+/status" -v -C 1
```

Résultat attendu : le message apparaît dans le terminal 1. Le message retained survit
à un `docker compose restart mosquitto` (persistance activée).

Les topics et formats JSON définitifs sont ceux du contrat MQTT v1.0.

## Se connecter au broker

| Depuis | Adresse | Remarque |
|---|---|---|
| Un programme sur **le même PC** (agent Python lancé dans VS Code) | `localhost:1883` | Cas le plus courant en développement |
| Un **autre conteneur Docker** | `mosquitto:1883` | Il doit rejoindre le réseau `gl3_net` (voir ci-dessous) |
| Un **autre PC** du réseau | `<IP du PC du broker>:1883` | Voir « Partager son broker » |

Dans le squelette d'agent, ces valeurs se règlent par variables d'environnement :
`MQTT_HOST` et `MQTT_PORT`.

### Rejoindre le réseau `gl3_net` depuis un autre module

Le broker doit être lancé d'abord (il crée le réseau). Dans le `docker-compose.yml` du module :

```yaml
services:
  mon_agent:
    build: .
    environment:
      - MQTT_HOST=mosquitto
      - MQTT_PORT=1883
      - AGENT_NAME=vision_ch12     # nom imposé par le contrat
    networks: [gl3_net]

networks:
  gl3_net:
    external: true                 # réseau déjà créé par le compose du broker
```

### Partager son broker avec un autre PC (essais d'intégration)

1. Trouver son adresse IP locale : `ipconfig` (Windows), `ip a` (Linux), `ifconfig` (macOS).
2. Autoriser le port **1883** entrant dans le pare-feu.
3. Les PC doivent être sur le même réseau (certains Wi-Fi d'université isolent les clients).
4. Test depuis l'autre PC : `mosquitto_pub -h <IP> -t test -m hello`.

Attention : avec `allow_anonymous true`, n'importe qui sur le réseau peut publier.
À limiter à un test court sur un réseau de confiance. Pour restreindre le broker à son
PC, remplacer `"1883:1883"` par `"127.0.0.1:1883:1883"` dans `ports:`.

## Contrat MQTT : rappel utile

| Élément | Valeur |
|---|---|
| Alertes (chute, décision, annulation, sécurité) | QoS 1, non retained |
| Heartbeat `agents/{agent}/heartbeat` | QoS 0, toutes les 5 s |
| Status `agents/{agent}/status` (Last Will) | QoS 1, **retained** |
| Nom d'agent | minuscules, identique à `source` et au CN du certificat (ex. `comm`) |
| Format | JSON UTF-8 avec `version`, `id`, `source`, `horodatage` |

Mosquitto ne « crée » pas les topics : ils existent dès qu'un client publie.
Le QoS se règle côté client (publish et subscribe), pas dans le broker.

## Healthcheck

Le conteneur est testé toutes les 10 s : une commande s'abonne à un topic système
(`$SYS/#`) et attend un message. `docker compose ps` affiche alors `healthy` ou `unhealthy`.

```bash
docker inspect --format "{{json .State.Health}}" mosquitto
```

> Le healthcheck utilise le port 1883 sans authentification. Quand P7 passera sur
> TLS/mTLS (port 8883, anonyme interdit), il devra être adapté.

## Commandes utiles

| Besoin | Commande |
|---|---|
| Voir les logs | `docker compose logs -f mosquitto` |
| Redémarrer | `docker compose restart mosquitto` |
| Mettre à jour l'image | `docker compose pull && docker compose up -d` |
| Lister les conteneurs | `docker ps -a` |
| Vérifier la syntaxe du compose | `docker compose config` |
| Supprimer aussi le réseau | `docker compose down` |

## Dépannage

| Problème | Cause probable | Solution |
|---|---|---|
| `no configuration file provided` | Mauvais dossier | `cd` vers le dossier du compose ou option `-f` |
| `Cannot connect to the Docker daemon` | Docker Desktop non lancé | Lancer Docker Desktop, attendre « running » |
| `port is already allocated` | Le port 1883 est déjà utilisé | Changer en `"1884:1883"` dans `ports:` |
| `Permission denied` sur `data/` (Linux) | Mosquitto tourne avec l'UID 1883 | `sudo chown -R 1883:1883 mosquitto/data` |
| Modification de la config sans effet | Lue seulement au démarrage | `docker compose restart mosquitto` |
| Erreurs de volume (Windows) | Projet dans OneDrive | Déplacer le projet hors de OneDrive, ou dans WSL |
| Le broker n'accepte que le local | `mosquitto.conf` absent ou vide | Vérifier `mosquitto/config/mosquitto.conf` |

## Limites et suite

- **Sécurité :** configuration de développement. P7 ajoute TLS/mTLS, interdit les connexions
  anonymes, active les ACL et le port 8883 (le 1883 sera désactivé).
- **Haute disponibilité :** P5 réutilise cette configuration pour déployer 2 brokers
  derrière HAProxy (mode TCP).
- **Pare-feu :** P4 ouvre 1883 en développement, 8883 au final.

## Règles d'équipe rappelées

Tests isolés d'abord avec des simulateurs · un dossier Git et un `docker-compose` par module ·
aucune image ne quitte la passerelle, seuls des événements pseudonymisés circulent.