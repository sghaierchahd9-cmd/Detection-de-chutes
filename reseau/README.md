# P5 — Réseau de transport et laboratoire P4/P5

Ce dossier est le guide de l'infrastructure réseau utilisée par tous les agents. P5 fournit les brokers MQTT redondants, TLS/mTLS, WireGuard, HAProxy/Keepalived et les outils de mesure. Containerlab contient également le pare-feu, les VLAN, Suricata et les nœuds du labo, utilisés par P3/P4.

Pour cloner et démarrer P1–P7 sur une nouvelle machine, commencer par le [guide général](../README.md). Ce document décrit les composants et le déploiement réseau autonome.

Ce dossier contient tout le réseau du projet : le labo containerlab (P4), le tunnel
WireGuard et la priorité (P5), la haute disponibilité du broker (P5) et les mesures (P5).

```
reseau/
├── images/node/Dockerfile        image unique de tous les nœuds (Ubuntu + outils réseau)
├── containerlab/                 [P4] le labo complet, démarrable en UNE commande
│   ├── gl3.clab.yml              la topologie (nœuds + câbles)
│   ├── deploy.sh / destroy.sh    démarrer / arrêter
│   ├── scripts/                  démarrage de chaque nœud (pare-feu, switch, hôtes)
│   ├── fw/                       pare-feu : nftables.nft, kea-dhcp4.conf, unbound.conf, suricata/local.rules
│   ├── tests/                    tests automatiques (flux, DHCP/DNS, Suricata, isolement, tout_tester.sh)
│   ├── logs/suricata/eve.json    alertes Suricata (créé au démarrage, lu par P3)
│   └── captures/                 fichiers .pcap pour Wireshark
├── wireguard/                    [P5] tunnel chiffré + priorité DSCP
│   ├── scripts/                  generer_cles.sh, monter_tunnel.sh, wgsrv-filtre.nft
│   ├── modeles/                  modèles des deux wg0.conf
│   ├── qos/qos.sh                DSCP + files d'attente (tc)
│   ├── banc/                     banc d'essai à 2 conteneurs (travail seul, sans le labo)
│   └── test_tunnel.sh
├── haproxy/                      [P5] 2 brokers + 2 HAProxy + Keepalived (VIP)
│   ├── haproxy.cfg  keepalived.conf.tpl  mosquitto/broker.conf.tpl
│   ├── scripts/                  start-broker.sh, start-haproxy.sh, certs_dev.sh
│   ├── docker-compose.yml        la même HA pour toute l'équipe (sans le labo)
│   └── tests/test_tls_bout_en_bout.sh
├── mesures/                      [P5] mesures et pannes
│   ├── 1_reference_et_cout_wg.sh 2_test_priorite.sh 3_scenario_bascule.sh
│   ├── 4_pannes_netem.sh 5_captures_wireshark.sh
│   ├── sonde_latence.py          sonde + métriques Prometheus (pour P7)
│   ├── test_bascule.py           compte les alertes perdues pendant une panne
│   └── resultats/                les résultats de tes mesures (à mettre dans le rapport)
└── opnsense/README_opnsense.md   comment recopier les mêmes règles sur un vrai OPNsense
```

## 1. Schéma du labo

```
                                          Internet
                                              │ eth0 (NAT)
   ┌──────────┐ câble     ┌────────────┐  ┌───┴──────────────────────────────┐
   │ caméra   │analogique │ passerelle │  │ fw  pare-feu / routeur (« OPNsense ») │
   │ (pas d'IP)├──────────┤ edge       │  │ nftables + Kea + Unbound + Suricata   │
   └──────────┘           │10.10.20.10 │  │ 10.10.20.1 .30.1 .40.1 .99.1          │
                          │ wg0 .100.1 │  └───┬──────────────────────────────┘
                          └─────┬──────┘      │ eth1 = TRUNK (VLAN 20,30,40,99 étiquetés)
                                │ VLAN 20     │
   attaquant (DHCP) ───────────┤        ┌────┴─────────────────────────────┐
                                └────────┤ sw  switch (pont Linux + VLAN)     │
                                         └─┬────┬────┬────┬────┬────┬────┬──┘
                               VLAN 30     │    │    │    │    │    │    │ VLAN 40
                                     wgsrv  broker1 broker2 haproxy1 haproxy2 supervision   admin
                                   10.10.30.2  .11   .12    .13     .14      .40      10.10.40.10
                                   wg0 .100.2               └── VIP 10.10.30.10 ──┘

   Tunnel WireGuard : edge (10.10.100.1) ════ UDP 51820 à travers le pare-feu ════ wgsrv (10.10.100.2)
```

## 2. Plan d'adressage (identique au dossier d'architecture)

Une plage `10.10.X.0/24` par VLAN, X = numéro du VLAN. Le pare-feu est toujours `.1`.

| VLAN | Nom | Sous-réseau | Pare-feu | DHCP (Kea) |
|---|---|---|---|---|
| 20 | PASSERELLE | 10.10.20.0/24 | 10.10.20.1 | .100 à .199 |
| 30 | SERVEURS | 10.10.30.0/24 | 10.10.30.1 | non (adresses fixes) |
| 40 | ADMIN | 10.10.40.0/24 | 10.10.40.1 | .100 à .199 |
| 99 | QUARANTAINE | 10.10.99.0/24 | 10.10.99.1 | non (aucun flux) |
| – | Tunnel WireGuard | 10.10.100.0/30 | – | .1 passerelle, .2 serveur |

Il n'y a **pas de VLAN caméras** : les caméras sont **analogiques** (pas d'adresse IP).
Chacune est reliée par un câble direct à sa passerelle edge, qui est le seul équipement
réseau de la chambre.

| Composant | Adresse | Nom DNS (`gl3.lan`) |
|---|---|---|
| Serveur WireGuard (bout « serveurs » du tunnel) | 10.10.30.2 | wgsrv |
| IP virtuelle du broker (HAProxy + Keepalived) | 10.10.30.10 | broker |
| Broker 1 / Broker 2 (Mosquitto) | 10.10.30.11 / .12 | broker1 / broker2 |
| HAProxy 1 / HAProxy 2 | 10.10.30.13 / .14 | haproxy1 / haproxy2 |
| Backend (API) / PostgreSQL | 10.10.30.20 / .21 | api / postgres |
| Agents P2 / P3 / P4 / P6 / P7 intégrés au Containerlab | namespace supervision, 10.10.30.40 | verif, securite, isolement, comm, supervision |
| Prometheus + Grafana | 10.10.30.40 | grafana |
| Passerelle edge chambre 12 | 10.10.20.10 | passerelle-ch12 |
| PC d'administration | 10.10.40.10 | admin |

`10.10.30.2`, `.13` et `.14` sont des adresses ajoutées par rapport au dossier
d'architecture (libres dans le plan) : à faire valider par l'équipe.

## 3. Matrice des flux (ce qui a le droit de passer le pare-feu)

Règle d'or : **tout est refusé**, sauf les lignes ci-dessous. Chaque refus est compté et journalisé.

| N° | Source | Destination | Port | À quoi ça sert |
|---|---|---|---|---|
| F1 | Passerelle 10.10.20.10 | Serveur WireGuard 10.10.30.2 | UDP 51820 | Tunnel chiffré : transporte les alertes MQTT (8883 à l'intérieur) |
| F2 | Admin 10.10.40.10 | VLAN 30 | TCP 22, 3000, 8000, 8080, 8404, 9090, 9093 | SSH, Grafana, P6, métriques, API, stats HAProxy, Prometheus, Alertmanager |
| F3 | Admin | Passerelle | TCP 22 | Maintenance |
| F4 | Supervision 10.10.30.40 | Passerelle | TCP 9100, 9105 | Métriques de la passerelle + sonde de latence (P5) |
| F5 | VLAN 30 | Internet | TCP 443, 587 | Telegram / SMS (HTTPS), email |
| F6 | VLAN 20, 30, 40 | Pare-feu | UDP/TCP 53 | DNS (Unbound) |
| F7 | VLAN 20, 40 | Pare-feu | UDP 67 | DHCP (Kea) |
| F8 | Passerelle | Internet | UDP 123 | NTP : horloge juste = mesures de latence justes |
| F9 | Admin | Pare-feu | TCP 22 | Administration du pare-feu |
| T1 | Passerelle (si ajoutée au set `iperf_autorise`) | Serveur WireGuard | TCP/UDP 5201, ping | Tests de P5, **fermé par défaut** |
| – | VLAN 99 (quarantaine) | tout | tout | **Refusé** |
| – | IP du set `quarantaine` | tout | tout | **Refusé**, même les connexions déjà ouvertes |
| – | Passerelle ↔ autre équipement du VLAN 20 | | | **Refusé** dans le switch (ports isolés) |
| – | Tout le reste | | | **Refusé + journalisé** (`GL3-REFUS-...`) |

À l’intérieur du tunnel, le serveur WireGuard filtre encore : la passerelle ne peut
joindre **que** `10.10.30.10` sur 8883. Le port 1883 est désactivé et ne doit pas être autorisé.

Ports du broker (contrat §7) : 8883/TCP uniquement à travers le pare-feu ; 1883 est bloqué et ne traverse jamais le pare-feu.

## 4. Démarrage rapide

Sous Windows, lance ce labo depuis Ubuntu/WSL avec le moteur Docker natif de
la distribution. Docker Desktop ne doit pas fournir l'integration Docker pour
Ubuntu : Containerlab a besoin d'acceder aux namespaces reseau du moteur afin
de creer les interfaces `eth1`, `eth2`, etc. Verifier avant le deploiement :

```bash
docker info --format '{{.OperatingSystem}}'
```

La sortie doit nommer Ubuntu/Linux, pas Docker Desktop. Le guide officiel
Containerlab decrit cette configuration pour Windows :
<https://containerlab.dev/windows/>. `deploy.sh` refuse maintenant Docker
Desktop et verifie que les liens existent avant d'annoncer que le labo est pret.

```bash
cd reseau/containerlab
sudo ./deploy.sh                       # construit, génère clés et certificats de test, démarre
sudo ./tests/tout_tester.sh            # tests P4 + P5 non destructifs
sudo ./destroy.sh                      # tout arrêter
```

Les guides détaillés sont à la racine : `GUIDE_P4_Reseau_A.md` et `GUIDE_P5_Reseau_B.md`. L’intégration P1-P7 dans le plan de données P5 est documentée dans [`containerlab/INTEGRATION_AGENTS_P5.md`](containerlab/INTEGRATION_AGENTS_P5.md).
