#!/usr/bin/env bash
# Déclenche un flood MQTT borné dans le labo pour faire isoler la passerelle
# Vision Ch12 par P3/P4, puis envoie automatiquement l'ordre MQTT "lever".
# Cible uniquement le broker Containerlab 10.10.30.10 et l'IP du labo
# 10.10.20.10. L'isolement coupe la connexion MQTT de P1 pendant le test.
# Usage : bash ./tests/test_isolement_vision_ch12.sh [secondes d'isolement]
# Durée de démonstration par défaut : 30 s ; maximum : 180 s.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAB_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$LAB_DIR"

fail() { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
DUREE_DEMO="${1:-30}"
[[ "$DUREE_DEMO" =~ ^[0-9]+$ ]] || fail 'La durée doit être un nombre entier de secondes.'
(( DUREE_DEMO >= 1 && DUREE_DEMO <= 180 )) \
  || fail 'La durée doit être comprise entre 1 et 180 secondes.'
running() {
  [[ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null || true)" == true ]]
}
is_ip_quarantined() {
  docker exec clab-gl3-fw nft list set inet gl3 quarantaine 2>/dev/null \
    | grep -q '10.10.20.10'
}
port_in_vlan99() {
  docker exec clab-gl3-sw bridge vlan show dev eth2 2>/dev/null \
    | grep -Eq '(^|[[:space:]])99([[:space:]]|$)'
}

for container in clab-gl3-fw clab-gl3-sw clab-gl3-edge \
                 gl3-agent-vision gl3-agent-securite gl3-agent-isolement; do
  running "$container" || fail "$container n'est pas démarré. Démarre le projet avant ce test."
done

[[ "$(docker exec gl3-agent-securite printenv AUTORISER_ISOLEMENT 2>/dev/null || true)" == 1 ]] \
  || fail 'P3 ne permet pas l’isolement automatique (AUTORISER_ISOLEMENT n’est pas activé).'

if is_ip_quarantined || port_in_vlan99; then
  fail 'Vision Ch12 semble déjà isolée. Rétablis-la avant de lancer ce scénario.'
fi

docker exec clab-gl3-edge test -r /gl3/certs-test/ca.crt || fail 'CA P5 absente dans le nœud edge.'
docker exec clab-gl3-edge test -r /gl3/certs-test/agents/vision_ch12.crt || fail 'Certificat client Vision absent.'
docker exec clab-gl3-edge test -r /gl3/certs-test/agents/vision_ch12.key || fail 'Clé client Vision absente.'
docker exec clab-gl3-edge sh -lc 'command -v mosquitto_pub >/dev/null' \
  || fail 'mosquitto_pub absent du nœud edge.'

restore_vision_ch12() {
  if ! is_ip_quarantined && ! port_in_vlan99; then
    echo 'Aucun isolement actif à lever.'
    return 0
  fi

  echo 'Envoi de l’ordre de rétablissement P4…'
  docker exec -i gl3-agent-securite python - <<'PY'
import json
import time
import uuid
import paho.mqtt.client as mqtt

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test-lever-vision-ch12")
client.tls_set(
    ca_certs="/p5-certs/ca.crt",
    certfile="/p5-certs/client.crt",
    keyfile="/p5-certs/client.key",
)
client.connect("10.10.30.10", 8883, 10)
client.loop_start()
deadline = time.monotonic() + 10
while not client.is_connected() and time.monotonic() < deadline:
    time.sleep(0.1)
if not client.is_connected():
    raise SystemExit("P3 ne peut pas joindre le broker pour envoyer l’ordre de rétablissement.")

ordre = {
    "version": 1,
    "id": uuid.uuid4().hex[:8],
    "source": "securite",
    "horodatage": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "action": "lever",
    "equipement": "vision_ch12",
    "ip": "10.10.20.10",
    "score": 0.1,
    "raison": "fin_test",
}
info = client.publish("securite/isolement", json.dumps(ordre), qos=1)
info.wait_for_publish(timeout=10)
client.disconnect()
client.loop_stop()
print("Ordre envoyé.")
PY

  for _ in {1..20}; do
    if ! is_ip_quarantined && ! port_in_vlan99; then
      echo 'Quarantaine levée et VLAN 20 restauré.'
      return 0
    fi
    sleep 1
  done
  echo 'ERREUR : P4 n’a pas confirmé le rétablissement. Vérifie nftables et le VLAN eth2.' >&2
  return 1
}

on_exit() {
  local status=$?
  trap - EXIT
  if ! restore_vision_ch12; then
    echo 'ATTENTION : rétablissement automatique incomplet ; vérifie le pare-feu et le switch du labo.' >&2
    status=1
  fi
  exit "$status"
}
trap on_exit EXIT

echo 'Envoi de 55 messages synthétiques Vision Ch12 au broker du labo…'
docker exec clab-gl3-edge bash -lc '
for i in $(seq 1 55); do
  printf "{\"version\":1,\"id\":\"vision-test-%s\",\"source\":\"vision_ch12\",\"horodatage\":\"%s\"}\n" \
    "$i" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
done | mosquitto_pub \
  -h 10.10.30.10 -p 8883 \
  --cafile /gl3/certs-test/ca.crt \
  --cert /gl3/certs-test/agents/vision_ch12.crt \
  --key /gl3/certs-test/agents/vision_ch12.key \
  -q 1 -t agents/vision_ch12/test -l
'

echo 'Attente de l’isolement P3/P4 (maximum 20 secondes)…'
for _ in {1..20}; do
  if is_ip_quarantined && port_in_vlan99; then
    echo 'Passerelle Vision Ch12 isolée : quarantaine nftables et VLAN 99 confirmés.'
    break
  fi
  sleep 1
done
is_ip_quarantined && port_in_vlan99 \
  || fail 'P3/P4 n’a pas appliqué l’isolement dans le délai prévu.'

echo "Isolement maintenu ${DUREE_DEMO} secondes pour la démonstration…"
sleep "$DUREE_DEMO"
restore_vision_ch12
trap - EXIT

docker exec clab-gl3-edge nc -z -w 3 10.10.30.10 8883 \
  || fail 'Le broker reste inaccessible depuis la passerelle après le rétablissement.'
echo 'Test terminé : Vision Ch12 est rétablie et le broker est joignable.'
