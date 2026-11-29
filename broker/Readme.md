# Broker MQTT GL3

Configuration cible du broker Mosquitto conforme au contrat MQTT v1.0 : TLS/mTLS sur `8883/TCP`, connexions anonymes interdites, ACL par identité de certificat, et port `1883/TCP` désactivé.

## Certificats

Depuis la racine du dépôt, créer la CA locale, le certificat serveur et les certificats clients :

```bash
python -m pip install -r broker/requirements.txt
python broker/generate_certs.py
```

Le script génère `ca.crt`, `broker.crt`/`broker.key` et une paire certificat/clé pour chaque agent du contrat. Le certificat serveur contient les SAN `mosquitto`, `localhost` et `127.0.0.1`; ajoute le nom DNS ou l’IP virtuelle de HAProxy au SAN avant de l’utiliser comme adresse MQTT.

Les clés privées, dont `ca.key`, restent dans `certs/` et sont exclues de Git. Ne partage que `ca.crt` et la paire client de l’agent concerné. Chaque conteneur agent règle `TLS_CERT` et `TLS_KEY` vers sa propre paire; le CN doit correspondre exactement à son nom d’agent.

## Générer les ACL

Mosquitto utilise le CN du certificat comme nom d’utilisateur. Les identités Vision (`vision_chNN`) et les topics (`site/chambreNN/...`) n’ont pas exactement le même préfixe; le générateur applique la même règle à chaque chambre et écrit les entrées exactes nécessaires pour garantir qu’un agent ne publie que sur sa chambre.

Depuis la racine du dépôt, avant de démarrer le broker :

```bash
python broker/generate_acl.py --vision-rooms 12
```

Pour plusieurs chambres, fournir la liste complète, par exemple `--vision-rooms 12,13,14`. Régénérer les ACL après tout ajout ou retrait d’un agent Vision, puis redémarrer Mosquitto.

## Démarrer

Depuis le dossier `broker/` :

```bash
docker compose up -d
docker compose logs -f mosquitto
```

Mosquitto ne démarre pas si les certificats requis manquent ou sont invalides. Les agents se connectent à `mosquitto:8883` depuis le réseau Docker `gl3_net`, ou à l’adresse du broker sur le port `8883` depuis l’hôte.

## Contrôles d’accès

Le niveau `debug` est activé pour que P3 puisse reconnaître les publications refusées par l’ACL (`Denied PUBLISH`). Il journalise aussi les échanges MQTT détaillés : configurez une rotation et une rétention des journaux adaptées à la charge avant un déploiement durable.

- `vision_chNN` publie seulement sur `site/chambreNN/chute` et `agents/vision_chNN/#`, et ne lit aucun topic.
- Les droits des autres agents suivent le tableau ACL de [`../CONTRAT_MQTT.md`](../CONTRAT_MQTT.md).
- Les publications ou lectures hors ACL sont refusées par Mosquitto.
- En production, n’exposer que `8883/TCP`; le port `1883/TCP` est désactivé.

Après modification de `mosquitto.conf` ou de l’ACL, redémarrer le service :

```bash
docker compose restart mosquitto
```
