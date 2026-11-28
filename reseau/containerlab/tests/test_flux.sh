#!/bin/bash
# Test de NON-RÉGRESSION du pare-feu (P4, tâche 7).
# Rejoue TOUTE la matrice des flux : ce qui doit passer passe, le reste est refusé.
# À relancer après CHAQUE modification de fw/nftables.nft :
#   sudo ./tests/test_flux.sh
cd "$(dirname "$0")" && source ./lib.sh

titre "Préparation : faux services sur les nœuds"
for n in wgsrv supervision edge admin fw; do arreter_ecoute $n; done
ecouter wgsrv 22; ecouter supervision 3000; ecouter supervision 8080; ecouter edge 22; ecouter edge 9100
ecouter admin 22; ecouter fw 22; ecouter wgsrv 5201
sleep 1

titre "Flux AUTORISÉS (matrice)"
if dx edge wg show wg0 >/dev/null 2>&1; then
    verifier "F1 passerelle -> serveur WireGuard (ping dans le tunnel)" ok dx edge ping -c 2 -W 2 10.10.100.2
else
    passer "F1 tunnel WireGuard pas encore monté (partie P5)"
fi
verifier "F2 admin -> serveurs SSH (wgsrv:22)"            ok    tcp admin 10.10.30.2 22
verifier "F2 admin -> Grafana (10.10.30.40:3000)"         ok    tcp admin 10.10.30.40 3000
verifier "F2 admin -> P6 tableau soignant (10.10.30.40:8080)" ok tcp admin 10.10.30.40 8080
verifier "F3 admin -> passerelle SSH"                     ok    tcp admin 10.10.20.10 22
verifier "F4 supervision -> passerelle métriques :9100"   ok    tcp supervision 10.10.20.10 9100
verifier "F6 DNS passerelle -> broker.gl3.lan"            ok    bash -c "docker exec $LAB-edge dig +short +time=2 @10.10.20.1 broker.gl3.lan | grep -qx 10.10.30.10"
verifier "F6 DNS admin -> wgsrv.gl3.lan"                  ok    bash -c "docker exec $LAB-admin dig +short +time=2 @10.10.40.1 wgsrv.gl3.lan | grep -qx 10.10.30.2"
verifier "F9 admin -> pare-feu SSH"                       ok    tcp admin 10.10.40.1 22
if dx fw curl -s -m 4 -o /dev/null https://api.telegram.org; then
    verifier "F5 serveurs -> Internet HTTPS (Telegram)"   ok    dx supervision curl -s -m 5 -o /dev/null https://api.telegram.org
else
    passer "F5 pas d'accès Internet depuis le labo"
fi

titre "Flux REFUSÉS (tout le reste)"
verifier "passerelle -> broker1:8883 en direct (hors tunnel)"  refus tcp edge 10.10.30.11 8883
verifier "passerelle -> broker1:1883 bloqué"                  refus tcp edge 10.10.30.11 1883
verifier "passerelle -> admin SSH"                            refus tcp edge 10.10.40.10 22
verifier "passerelle -> Internet HTTPS"                       refus dx edge curl -s -m 3 -o /dev/null https://1.1.1.1
verifier "serveur -> admin SSH"                               refus tcp supervision 10.10.40.10 22
verifier "serveur WireGuard -> passerelle SSH"                refus tcp wgsrv 10.10.20.10 22
verifier "admin -> broker:8883 (pas dans la matrice)"         refus tcp admin 10.10.30.11 8883
verifier "admin -> broker:1883 bloqué"                        refus tcp admin 10.10.30.11 1883
verifier "T1 iperf3 fermé par défaut (passerelle -> wgsrv:5201)" refus tcp edge 10.10.30.2 5201

ATT_IP=$(dx attaquant ip -4 -o addr show eth1 | awk '{print $4}' | cut -d/ -f1)
if [ -n "$ATT_IP" ]; then
    verifier "attaquant -> passerelle (même VLAN, ports isolés)" refus dx attaquant ping -c 2 -W 1 10.10.20.10
    verifier "attaquant -> broker1:8883"                          refus tcp attaquant 10.10.30.11 8883
    verifier "attaquant -> broker1:1883"                          refus tcp attaquant 10.10.30.11 1883
    verifier "attaquant -> pare-feu SSH"                          refus tcp attaquant 10.10.20.1 22
else
    passer "attaquant sans adresse DHCP (voir test_dhcp_dns.sh)"
fi

titre "Compteurs de refus du pare-feu"
dx fw nft list counters table inet gl3 | grep -E "counter|packets"

for n in wgsrv supervision edge admin fw; do arreter_ecoute $n; done
bilan
