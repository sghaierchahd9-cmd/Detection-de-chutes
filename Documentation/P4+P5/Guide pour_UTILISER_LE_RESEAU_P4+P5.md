# Utiliser le réseau du projet (P4 + P5) — mode d'emploi pour l'équipe

Ce document explique, étape par étape, comment démarrer et utiliser le réseau :
le labo (pare-feu, VLAN, Suricata, tunnel), la haute disponibilité du broker et l'agent Isolement.
Chaque étape indique le résultat attendu (✅).

```
caméra ══ passerelle 10.10.20.10 ══ tunnel WireGuard (chiffré, prioritaire) ══► pare-feu ══► serveurs VLAN 30
                                                                                       │
                     agents ──► 10.10.30.10 (VIP) ──► HAProxy 1/2 ──► broker1 (actif) / broker2 (secours)
```
Plan d'adressage et matrice des flux : `reseau/README.md`.

---

## 1. Préparer la machine (une seule fois)

Machine **Linux** (ou VM Ubuntu) avec au moins **4 Go de RAM, 2 CPU, 15 Go de disque**.
Fermer les applications lourdes (navigateur…) pendant les tests de mesure.

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git curl python3-pip mosquitto-clients
sudo usermod -aG docker $USER
bash -c "$(curl -sL https://get.containerlab.dev)"
sudo apt install -y linux-modules-extra-$(uname -r)
sudo modprobe 8021q wireguard sch_htb sch_netem
```
Se déconnecter puis se reconnecter (pour le groupe `docker`).

✅ `docker --version`, `docker compose version` et `containerlab version` répondent.

---

## 2. Démarrer le labo réseau

```bash
cd reseau/containerlab
sudo ./deploy.sh
```
La première fois, la construction de l'image prend environ 5 minutes.

✅ La dernière ligne affichée contient `10.10.30.13/24 10.10.30.10/24`.

Commandes utiles :
| Besoin | Commande |
|---|---|
| voir les 12 nœuds | `sudo containerlab inspect -t gl3.clab.yml` |
| entrer dans un nœud | `docker exec -it clab-gl3-<nœud> bash` (ex. `clab-gl3-edge`) |
| voir le démarrage d'un nœud | `docker logs clab-gl3-<nœud>` |

---

## 3. Vérifier que tout fonctionne

```bash
sudo ./tests/tout_tester.sh
```
✅ `TOUS LES TESTS SONT VERTS` (DHCP/DNS, matrice des flux, Suricata, tunnel, TLS).

---

## 4. Démarrer le broker et l'agent Isolement

Depuis la racine du dépôt.

**4.1 Configuration de l'agent** (une seule fois)
```bash
cp config/isolement.env.example config/isolement.env
openssl rand -hex 24
```
Ouvrir `config/isolement.env` et régler ces lignes (le jeton est celui affiché par `openssl`) :
```
MQTT_HOST=mosquitto
MQTT_PORT=8883
TLS_CA=/certs/ca.crt
TLS_CERT=/certs/isolement.crt
TLS_KEY=/certs/isolement.key
EXECUTEUR=docker
ISOLEMENT_API_TOKEN=<jeton>
```
`config/isolement.env` n'est pas versionné : chacun crée le sien.

**4.2 Démarrage** (le broker d'abord : il crée le réseau `gl3_net`)
```bash
cd broker && docker compose up -d && cd ..
cd isolement && docker compose up -d --build && cd ..
curl -s localhost:8090/sante; echo
```
✅ `{"etat": "ok", "executeur": "nftables", "broker_connecte": true}`

**4.3 Test**
```bash
cd reseau/containerlab
sudo ISOLEMENT_API_TOKEN=<jeton> ./tests/test_isolement.sh
```
✅ `Bilan : 10 réussis, 0 échoués`

---

## 5. Mesures réseau (optionnel)

Depuis `reseau/containerlab`. Les résultats sont écrits dans `reseau/mesures/resultats/`.

| Commande | Mesure | ✅ Attendu |
|---|---|---|
| `sudo ../mesures/1_reference_et_cout_wg.sh` | latence et débit sans / avec tunnel | chiffres sur les deux lignes |
| `sudo ../mesures/2_test_priorite.sh` | ping des alertes pendant une saturation | ligne `on` beaucoup plus basse que `sansprio` |
| `sudo ../mesures/3_scenario_bascule.sh` | panne d'un broker, puis d'un HAProxy | `PERDUS : 0` |
| `sudo ../mesures/4_pannes_netem.sh campagne` | retard, pertes, coupure de 15 s | coupure : `PERDUS : 0` |
| `sudo ../mesures/5_captures_wireshark.sh` | captures `.pcap` pour Wireshark | fichiers dans `reseau/containerlab/captures/` |

---

## 6. Brancher son agent sur le réseau

Deux possibilités selon le besoin :

**A. Développement simple — broker unique de P6**
```
MQTT_HOST=mosquitto     MQTT_PORT=8883     TLS/mTLS obligatoire (réseau Docker : gl3_net)
```

**B. Haute disponibilité — 2 brokers + VIP (P5)**
```bash
cd broker && docker compose down && cd ..
docker network rm gl3_net
cd reseau/haproxy
bash scripts/certs_dev.sh            # certificats de test, en attendant ceux de P7
docker compose up -d --build
```
Puis, dans la configuration de l'agent :
```
MQTT_HOST=10.10.30.10   MQTT_PORT=8883 (TLS/mTLS obligatoire)
```
Dans le `docker-compose.yml` de l'agent :
```yaml
    networks: [gl3_net]
networks:
  gl3_net:
    external: true
```
✅ Test MQTT avec certificats : port `8883`, CA et certificat client requis.
État des brokers : `http://10.10.30.10:8404/stats`.

**Recommandé pour les agents qui s'abonnent** (vérification, communication, supervision, sécurité,
isolement) : se connecter avec une session persistante (`clean_session=False`) et ignorer un message
dont l'`id` a déjà été traité (QoS 1 peut livrer un message deux fois).

---

## 7. Interfaces fournies aux autres membres

| Pour | Quoi | Où |
|---|---|---|
| P3 | alertes Suricata (une ligne JSON par alerte) | `reseau/containerlab/logs/suricata/eve.json` |
| P3 | ordres d'isolement par MQTT | topic `securite/isolement` (contrat §4.7) |
| P3 | ordres d'isolement par API (secours) | `POST http://<hôte>:8090/isoler` et `/lever`, en-tête `Authorization: Bearer <jeton>`, corps `{"equipement": "...", "ip": "...", "raison": "..."}` |
| P3 | équipements isolables | `isolement/inventaire.json` |
| P7 | métriques Prometheus (latence, HAProxy) | `reseau/mesures/prometheus_cibles_p5.yml` |
| Tous | compte rendu de chaque isolement | topic `agents/isolement/resultat` |

Exemple d'ordre d'isolement :
```bash
mosquitto_pub -h localhost -q 1 -t securite/isolement -m '{"version":1,"id":"x7y8z9","source":"securite","horodatage":"2026-11-27T10:00:00Z","action":"isoler","equipement":"attaquant_labo","ip":"10.10.20.100","score":0.92,"raison":"scan_ports"}'
```

---

## 8. Tout arrêter

```bash
cd reseau/containerlab && sudo ./destroy.sh && cd ../..
cd isolement && docker compose down && cd ..
cd broker && docker compose down && cd ..
cd reseau/haproxy && docker compose down && cd ../..     # si la HA (6.B) a été démarrée
```

---

## 9. Fichiers à ne jamais versionner

Générés automatiquement et déjà exclus par `.gitignore` :
`config/isolement.env`, `reseau/wireguard/cles/`, `reseau/wireguard/generated/`,
`reseau/haproxy/certs/`, `reseau/containerlab/logs/`, `reseau/containerlab/captures/*.pcap`.
