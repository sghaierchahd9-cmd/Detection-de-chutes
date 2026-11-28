# Résultats des tests — Réseau P4 + P5

Mesures faites le **27/11/2026** dans le labo containerlab (VM Ubuntu, VirtualBox).
Seules les séries faites sur une machine **non surchargée** sont retenues : tests rapides
(12h45 et 18h40), priorité / Netem / référence (13h48 à 14h05), bascules après correctif (≈ 14h10),
isolement (19h09), MTU et captures (20h10).
Une série de 19h48 à 20h06 a été écartée : la VM saturée faussait les durées (ping max de 62 s,
202 messages envoyés au lieu de 400 en 40 s).

---

## 1. Synthèse

| Exigence | Résultat | Statut |
|---|---|---|
| Matrice des flux respectée (refus par défaut) | 18 flux testés sur 18 conformes | ✅ |
| DHCP + DNS + DNSSEC | 8 / 8 | ✅ |
| Détection d'intrusion (Suricata) | 4 types d'attaque détectés sur 4 | ✅ |
| Isolement d'un équipement suspect | 10 / 10 | ✅ |
| Tunnel chiffré, le pare-feu ne voit que l'UDP 51820 | 8 / 8 | ✅ |
| TLS de bout en bout à travers HAProxy | 4 / 4 | ✅ |
| Transport de l'alerte < 0,5 s | 0,7 ms en conditions normales | ✅ |
| Priorité de l'alerte sous saturation | ping 82,0 → 2,4 ms | ✅ |
| Aucune alerte perdue lors d'une panne | 0 perdu (broker, HAProxy, coupure 15 s) | ✅ |
| Limite identifiée | perte de paquets 20 % → transport ≈ 1,2 s | ⚠️ documenté |

---

## 2. P4 — Segmentation, filtrage, détection, isolement

### 2.1 Tests automatiques (`tout_tester.sh`, 2 exécutions identiques)

| Test | Réussis | Échoués | Ignorés |
|---|---|---|---|
| DHCP Kea + DNS Unbound + DNSSEC | 8 | 0 | 0 |
| Matrice des flux | 18 | 0 | 1 (F5 Internet HTTPS*) |
| Suricata | 4 | 0 | 0 |

\* F5 ignoré : l'antivirus de la machine hôte intercepte le HTTPS, le test ne peut pas conclure.
La règle de pare-feu correspondante est en place.

Détails DHCP / DNS : l'équipement en DHCP reçoit `10.10.20.100` (pool .100-.199) et la route
par défaut `10.10.20.1` ; `broker.gl3.lan → 10.10.30.10`, `broker1 → .11`, `wgsrv → 10.10.30.2`,
`passerelle-ch12 → 10.10.20.10` ; DNSSEC : `isc.org` authentifié (drapeau `ad`),
`dnssec-failed.org` rejeté (`SERVFAIL`).

### 2.2 Compteurs du pare-feu (fin de session)

| Compteur | Paquets | Signification |
|---|---|---|
| `refus_entree` | 4 | tentatives refusées vers le pare-feu lui-même |
| `refus_transit` | 1 364 | tentatives refusées entre zones (tests, scans, floods) |
| `refus_quarantaine` | 6 | paquets d'un équipement isolé bloqués |

### 2.3 Alertes Suricata (extrait de `eve.json`)

| Heure (UTC) | VLAN | Source → destination | Règle |
|---|---|---|---|
| 12:46:08 → 12:46:37 | 20 | 10.10.20.100 → 10.10.30.11 (ports 45 à 277) | 9000001 Scan de ports |
| 12:46:41 | 20 | 10.10.20.100 → 10.10.30.11:8883 | 9000002 Flood MQTT |
| 12:46:41 | 20 | 10.10.20.100 → 10.10.30.11:8883 | 9000004 MQTT hors tunnel |
| 12:46:45 | 20 | 10.10.20.100 → 10.10.30.11:1883 | 9000003 MQTT en clair |
| 12:45:33 | 20 | 10.10.20.10 → 10.10.30.11:8883 | 9000004 (test « passerelle hors tunnel ») |
| 12:45:45 | 40 | 10.10.40.10 → 10.10.30.11:8883 | 9000004 (test « admin → broker ») |
| 18:09:07 | **99** | 10.10.20.100 → 10.10.30.11:8883 | 9000004 — l'équipement est **dans le VLAN de quarantaine** |

Les deux dernières lignes montrent que Suricata voit aussi les tentatives refusées par le pare-feu,
et que le port de l'équipement isolé a bien été basculé dans le VLAN 99.

### 2.4 Isolement

| Étape vérifiée | Résultat |
|---|---|
| Ordre d'isolement par l'API de secours | IP ajoutée à la quarantaine du pare-feu |
| Port du switch de l'équipement | VLAN 20 → **VLAN 99** |
| L'équipement isolé joint le pare-feu / le broker | bloqué / bloqué |
| La passerelle saine continue de fonctionner | oui |
| Ordre d'isoler le broker (10.10.30.10) | **refusé** (infrastructure protégée) |
| Levée par MQTT (`securite/isolement`, comme l'agent de P3) | IP retirée, port revenu en VLAN 20, accès rétabli |
| **Bilan** | **10 réussis / 0 échoué** |

---

## 3. P5 — Tunnel, priorité, haute disponibilité, latence

### 3.1 Tunnel WireGuard et TLS

| Test | Réussis |
|---|---|
| Tunnel (montage, poignée de main, MQTT vers la VIP, pare-feu ne voit que UDP 51820 avec `tos 0xb8` = DSCP EF) | 8 / 8 |
| TLS de bout en bout (certificat reçu `CN=broker`, chaîne valide, mTLS exigé) | 4 / 4 |

### 3.2 Coût du tunnel

| Mesure (passerelle → serveur WireGuard) | Sans tunnel | Avec tunnel |
|---|---|---|
| Ping moyen | 0,092 ms | 1,084 ms |
| Débit TCP | 4 551 Mbit/s | 1 578 Mbit/s |
| UDP 5 Mbit/s : gigue / perte | voir note | 1,141 ms / 0 % |

![Coût du tunnel](img/cout_tunnel.png)

Le tunnel ajoute environ 1 ms et divise le débit par ~3 (chiffrement, +60 octets d'en-tête par paquet).
C'est sans effet pour le projet : une alerte fait quelques centaines d'octets.

**Note UDP sans tunnel :** une première mesure a donné 88,7 % de perte. Le contrôle suivant l'explique :
avec la taille UDP par défaut d'iperf3 (≈ 9 Ko par datagramme, découpé en fragments IP), 326 datagrammes
et une gigue de 36,7 ms ; avec des datagrammes de 1 200 octets (non fragmentés), 2 604 datagrammes,
0 % de perte et une gigue de 0,07 ms. Les gros datagrammes fragmentés sont perdus dès qu'un seul
fragment l'est. Les alertes (MQTT sur TCP, dans le tunnel) ne sont pas concernées.

### 3.3 Priorité des alertes (DSCP EF + files d'attente tc)

Liaison bridée à 10 Mbit/s, saturée par 30 Mbit/s de trafic non prioritaire ; ping mesuré dans le tunnel.

| Mode | Ping moyen | Ping max | Perte |
|---|---|---|---|
| Sans priorité (une seule file) | 82,0 ms | 106,7 ms | 0 % |
| **Avec priorité** | **2,4 ms** | 62,1 ms | 0 % |

![Priorité](img/priorite.png)

Classe urgente `1:10` : 41 paquets, 0 rejeté ; classe normale `1:20` : 1 423 paquets (13,4 Mo).
La priorité divise le temps de passage de l'alerte par **34** quand le réseau est saturé.

### 3.4 Dégradations du réseau (Netem, appliquées sur le pare-feu dans les deux sens)

| Scénario | Sondes / réponses | RTT médian | RTT p95 | RTT max | Transport aller estimé |
|---|---|---|---|---|---|
| Référence | 39 / 39 | 1,5 ms | 5,1 ms | 7,2 ms | **0,7 ms** |
| Retard 100 ms ± 20 ms | 39 / 39 | 215,6 ms | 420,7 ms | 767,3 ms | **107,8 ms** |
| Perte 5 % | 39 / 39 | 2,4 ms | 223,5 ms | 223,7 ms | **1,2 ms** |
| Perte 20 % | 34 / 25 (9 sans réponse en 5 s) | 2 417,5 ms | 5 423,2 ms | 5 924,0 ms | **1 208,8 ms** |

![Netem](img/netem.png)

Le budget de transport (< 500 ms) est tenu jusqu'à 5 % de perte et avec 100 ms de retard.
**Limite :** à 20 % de perte, TCP retransmet souvent et le transport dépasse 1 s ; l'alerte
arrive quand même, mais hors budget.

### 3.5 Pannes : aucune alerte perdue

| Scénario | Envoyés | Reçus | Perdus | Doublons | Reprise publieur | Reprise abonné | Latence max |
|---|---|---|---|---|---|---|---|
| Broker 1 arrêté — **sans** session de secours | 400 | 360 | **40** | 1 | 1,0 s | 4,0 s | 1,0 s |
| Broker 1 arrêté — avec session de secours (essai 1) | 400 | 400 | **0** | 1 | 1,0 s | 4,0 s | 3,9 s |
| Broker 1 arrêté — avec session de secours (essai 2) | 400 | 400 | **0** | 0 | 2,0 s | 3,0 s | 3,0 s |
| HAProxy portant la VIP arrêté (essai 1) | 400 | 400 | **0** | 0 | 3,0 s | 3,0 s | 3,9 s |
| HAProxy portant la VIP arrêté (essai 2) | 400 | 400 | **0** | 0 | 3,0 s | 3,0 s | 4,9 s |
| Coupure réseau totale de 15 s | 150 | 150 | **0** | 0 | 1,7 s | — | 18,0 s |

Au retour du broker 1 ou du HAProxy, les clients reviennent en 1,0 s. Lors de la panne HAProxy,
l'adresse virtuelle 10.10.30.10 passe de haproxy1 à haproxy2, puis revient sur haproxy1.

![Pertes](img/pertes_pannes.png)

**Pourquoi 40 pertes sans correctif :** le publieur s'est reconnecté au broker de secours 3 s avant
l'abonné ; le broker 2 n'avait pas encore de session pour l'abonné et a jeté les 40 messages publiés
entre-temps. **Correctif :** l'abonné crée à l'avance une session persistante sur le broker 2,
qui garde alors ses messages pendant son absence. À appliquer aux agents abonnés
(`clean_session=False` + session sur les deux brokers).

### 3.6 Latence de transport (sonde MQTT depuis la passerelle, à travers tunnel + HAProxy + broker)

La mesure 1883 ci-dessous est un ancien relevé de développement conservé à titre historique. La configuration actuelle accepte uniquement 8883 avec TLS/mTLS.

| Port | RTT médian | RTT max | Transport aller estimé |
|---|---|---|---|
| 1883 (sans TLS, développement) | 1,6 ms | 2,3 ms | 0,8 ms |
| 8883 (TLS + mTLS) | 3,9 ms | 14,4 ms | 1,9 ms |

Le chiffrement TLS ajoute environ 1 ms au transport ; on reste 250 fois sous le budget de 500 ms.

---

## 4. Fichiers sources

- Résultats bruts : `reseau/mesures/resultats/` (priorité, référence, Netem, bascules, coupure).
- Captures Wireshark : `reseau/containerlab/captures/1_edge_eth1.pcap`, `2_fw_vlan20.pcap`,
  `3_wgsrv_wg0.pcap`, `4_haproxy_eth1.pcap` (non versionnées, à commenter dans le rapport).
- Graphiques : `docs/reseau/img/`.
