#!/bin/bash
# Test du mécanisme d'isolement (P4, tâche 8 ; intégration P3 tâche 9).
# Prérequis : labo lancé + agent isolement lancé avec EXECUTEUR=docker
#   (cd isolement && docker compose -f docker-compose.yml -f docker-compose.docker.yml up -d --build)
# Utilisation : sudo ISOLEMENT_API_TOKEN=... ./tests/test_isolement.sh
cd "$(dirname "$0")" && source ./lib.sh
API=${API:-http://127.0.0.1:8090}
TOKEN=${ISOLEMENT_API_TOKEN:?donne le jeton : ISOLEMENT_API_TOKEN=... $0}
MQTT_HOTE=${MQTT_HOTE:-127.0.0.1}; MQTT_PORT=${MQTT_PORT:-8883}
MQTT_CA=${MQTT_CA:-${TLS_CA:-}}
MQTT_CERT=${MQTT_CERT:-${TLS_CERT:-}}
MQTT_KEY=${MQTT_KEY:-${TLS_KEY:-}}

api() { curl -s -m 5 -X POST "$API/$1" -H "Authorization: Bearer $TOKEN" -d "$2"; echo; }
mqtt_pub() {
    [ -r "$MQTT_CA" ] && [ -r "$MQTT_CERT" ] && [ -r "$MQTT_KEY" ] || return 1
    mosquitto_pub -h "$MQTT_HOTE" -p "$MQTT_PORT" --cafile "$MQTT_CA" \
        --cert "$MQTT_CERT" --key "$MQTT_KEY" -q 1 -t "$1" -m "$2"
}

ATT_IP=$(dx attaquant ip -4 -o addr show eth1 | awk '{print $4}' | cut -d/ -f1)
[ -n "$ATT_IP" ] || { echo "attaquant sans adresse"; exit 1; }
echo "Équipement suspect : attaquant_labo ($ATT_IP), port du switch eth3"

titre "Avant : l'attaquant joint encore son pare-feu"
verifier "attaquant -> 10.10.20.1 (ping)" ok dx attaquant ping -c 1 -W 1 10.10.20.1

titre "Ordre d'isolement par l'API de secours"
T0=$(date +%s%N)
api isoler "{\"equipement\":\"attaquant_labo\",\"ip\":\"$ATT_IP\",\"raison\":\"scan_ports\"}"
T1=$(date +%s%N)
echo "  durée de l'appel : $(( (T1-T0)/1000000 )) ms"
verifier "IP dans la quarantaine du pare-feu" ok \
    bash -c "docker exec $LAB-fw nft list set inet gl3 quarantaine | grep -q '$ATT_IP'"
verifier "port eth3 du switch passé dans le VLAN 99" ok \
    bash -c "docker exec $LAB-sw bridge vlan show dev eth3 | grep -q '99'"
verifier "attaquant -> 10.10.20.1 bloqué" refus dx attaquant ping -c 1 -W 1 10.10.20.1
verifier "attaquant -> broker bloqué"     refus tcp attaquant 10.10.30.11 8883
verifier "la passerelle saine marche toujours (DNS)" ok \
    bash -c "docker exec $LAB-edge dig +short +time=2 @10.10.20.1 broker.gl3.lan | grep -q 10.10.30.10"

titre "Infrastructure protégée : l'agent refuse d'isoler le broker"
api isoler '{"equipement":"broker","ip":"10.10.30.10"}' | grep -q refuse \
    && { echo "  [PASS] refus d'isoler 10.10.30.10"; PASS=$((PASS+1)); } \
    || { echo "  [FAIL] le broker aurait été isolé !"; FAIL=$((FAIL+1)); }

titre "Levée de l'isolement"
if command -v mosquitto_pub >/dev/null && mqtt_pub test/ping x 2>/dev/null; then
    echo "  levée par MQTT (topic securite/isolement, comme P3)"
    mqtt_pub securite/isolement \
      "{\"version\":1,\"id\":\"lv0001\",\"source\":\"securite\",\"horodatage\":\"$(date -u +%FT%TZ)\",\"action\":\"lever\",\"equipement\":\"attaquant_labo\",\"ip\":\"$ATT_IP\",\"score\":0.1,\"raison\":\"fin_alerte\"}"
    sleep 2
else
    echo "  levée par l'API (pas de broker local joignable)"
    api lever "{\"equipement\":\"attaquant_labo\",\"ip\":\"$ATT_IP\"}"
fi
verifier "IP retirée de la quarantaine" refus \
    bash -c "docker exec $LAB-fw nft list set inet gl3 quarantaine | grep -q '$ATT_IP'"
verifier "port eth3 revenu dans le VLAN 20" ok \
    bash -c "docker exec $LAB-sw bridge vlan show dev eth3 | grep -q '20'"
sleep 3   # le temps de renouveler l'adresse si besoin
verifier "attaquant -> 10.10.20.1 de nouveau possible" ok dx attaquant ping -c 2 -W 2 10.10.20.1
bilan
