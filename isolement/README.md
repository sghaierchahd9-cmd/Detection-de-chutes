# P4 — Agent d'isolement

P4 consomme les ordres P3 (`securite/isolement`), applique ou lève la quarantaine, puis publie le résultat sur `agents/isolement/resultat`. Son inventaire autorise uniquement les équipements déclarés. Une quarantaine peut modifier nftables et le VLAN du port d'accès dans le laboratoire Containerlab.

## Profil intégré du projet

Le conteneur est `gl3-agent-isolement`, configuré par `config/isolement.env`. Le lanceur général [`../README.md`](../README.md) démarre P4 avec les agents P1–P7. Dans le profil Containerlab, P4 partage le namespace de `clab-gl3-supervision` et reçoit l'accès au socket Docker pour piloter uniquement les nœuds `clab-gl3-fw` et `clab-gl3-sw` indiqués dans sa configuration.

Le mode `dryrun` est le choix sûr pour un test hors du laboratoire. L'exécuteur `docker` agit réellement sur le pare-feu et le switch Containerlab ; un ordre P3 peut couper la connectivité de P1. Après une démonstration, vérifier le VLAN et l'état de quarantaine puis émettre un ordre de levée avant d'arrêter ou de redémarrer le labo. Le script `scripts/stop-project.sh` tente de lever les quarantaines enregistrées avant la destruction du labo.

Pour consulter l'état de P4 et ses journaux :

```bash
docker logs --tail 100 gl3-agent-isolement
docker exec clab-gl3-fw nft list set inet gl3 quarantaine
docker exec clab-gl3-sw bridge vlan show dev eth2
```

Exécuter ces commandes dans Ubuntu/WSL, avec le Docker Engine natif du labo. Ne pas publier les secrets de `config/isolement.env` et ne pas monter le socket Docker hors du laboratoire prévu.

## Verifier P3 vers P4 sans action reseau

1. Copier `config/isolement.env.example` vers `config/isolement.env` et `config/securite.env.example` vers `config/securite.env`.
2. Dans les deux fichiers, remplacer les jetons d'exemple par exactement le meme secret. Garder `EXECUTEUR=dryrun` dans P4.
3. Demarrer P4 avec le compose de base (`docker compose up -d --build`). Il ne monte pas le socket Docker ; l'executeur par defaut est `dryrun`.
4. Verifier `GET http://localhost:8090/sante` et confirmer que la reponse indique `dryrun`.
5. Seulement apres cette verification, mettre `AUTORISER_ISOLEMENT=1` dans la configuration P3 et demarrer P3. Une demande recue sur `securite/isolement` est traitee et rapportee sur `agents/isolement/resultat`, mais aucune regle reseau n'est appliquee avec `dryrun`.

L'API HTTP de secours P4 utilise le meme jeton. P3 ne l'appelle que si le broker est indisponible. Le compose de base expose le port 8090 pour cet usage.

## Executeur reseau du labo

Pour le labo containerlab uniquement, regler `EXECUTEUR=docker` puis ajouter `-f docker-compose.docker.yml` aux commandes Compose P4. Cet override monte `/var/run/docker.sock` et donne au conteneur P4 la capacite d'agir sur le pare-feu et le switch du labo. Ne pas l'utiliser pour une verification `dryrun`.

## Refaire le test P4 dans Ubuntu / WSL

Ouvrir Ubuntu et aller dans le depot Windows (adapter le nom du dossier si necessaire) :

```bash
cd "/mnt/c/Users/ons sassi/Downloads/rizou/Detection-de-chutes"
```

1. Verifier que Docker et Containerlab repondent :

   ```bash
   docker version
   containerlab version
   ```

2. Dans `config/isolement.env`, regler `EXECUTEUR=docker`. Garder le jeton `ISOLEMENT_API_TOKEN` prive. Le script de test en aura besoin.

3. Demarrer le reseau Containerlab :

   ```bash
   cd reseau/containerlab
   sudo ./deploy.sh
   ```

4. Creer le reseau Docker utilise par le conteneur P4, puis demarrer P4 avec l'acces au socket Docker :

   ```bash
   docker network inspect gl3_net >/dev/null 2>&1 || docker network create gl3_net
   cd ../../isolement
   docker compose -f docker-compose.yml -f docker-compose.docker.yml up -d --build
   ```

5. Attendre que l'API P4 soit prete, puis lancer le test d'isolement :

   ```bash
   until curl -fsS http://localhost:8090/sante; do sleep 2; done
   cd ../reseau/containerlab
   export ISOLEMENT_API_TOKEN="$(sed -n 's/^ISOLEMENT_API_TOKEN=//p' ../config/isolement.env | head -n 1)"
   sudo env ISOLEMENT_API_TOKEN="$ISOLEMENT_API_TOKEN" ./tests/test_isolement.sh
   unset ISOLEMENT_API_TOKEN
   ```

   Le test doit afficher `Bilan : 10 reussis, 0 echoues`. Il verifie l'acces avant isolement, le blocage par le pare-feu et le VLAN 99, puis le retour au VLAN 20 apres la levee.

6. A la fin, arreter P4 et supprimer les noeuds du labo :

   ```bash
   cd ../../isolement
   docker compose -f docker-compose.yml -f docker-compose.docker.yml down
   cd ../reseau/containerlab
   sudo ./destroy.sh
   ```

7. Remettre `EXECUTEUR=dryrun` dans `config/isolement.env` apres le test. Cela evite que P4 essaie d'agir sur le Docker Engine lors d'un prochain demarrage hors labo.

Le test utilise l'API HTTP locale de P4 comme ordre de secours : il ne depend pas d'un broker MQTT en fonctionnement. Il agit uniquement sur les conteneurs du labo Containerlab; ne lance pas cette configuration avec un Docker Engine contenant des services que tu ne veux pas modifier.
