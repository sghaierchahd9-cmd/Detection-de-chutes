#!/bin/bash
# Test du tunnel WireGuard dans le labo (P5, tâches 2 et 4)
#   sudo ./reseau/wireguard/test_tunnel.sh
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
C=/gl3/certs-test

titre "Tunnel monté des deux côtés"
verifier "interface wg0 sur la passerelle"   ok dx edge  ip link show wg0
verifier "interface wg0 sur le serveur"      ok dx wgsrv ip link show wg0
verifier "ping dans le tunnel (10.10.100.1 -> .2)" ok dx edge ping -c 3 -W 2 10.10.100.2
verifier "poignée de main récente (< 3 min)" ok bash -c \
  "t=\$(docker exec $LAB-edge wg show wg0 latest-handshakes | awk '{print \$2}'); [ \$(( \$(date +%s) - t )) -lt 180 ]"
dx edge wg show wg0 | sed 's/^/    /'

titre "MQTT à travers le tunnel jusqu'à la VIP du broker"
dxd edge timeout 8 mosquitto_sub -h 10.10.30.10 -p 8883 \
  --cafile "$C/ca.crt" --cert "$C/sonde_latence.crt" --key "$C/sonde_latence.key" \
  -t test/tunnel -C 1 -W 8 -i sub_tunnel
sleep 1
dx edge mosquitto_pub -h 10.10.30.10 -p 8883 \
  --cafile "$C/ca.crt" --cert "$C/sonde_latence.crt" --key "$C/sonde_latence.key" \
  -t test/tunnel -q 1 -m '{"test":"tunnel"}' -i pub_tunnel
verifier "publication passerelle -> VIP 10.10.30.10 via wg0" ok \
  bash -c "docker exec $LAB-edge ip route get 10.10.30.10 | grep -q 'dev wg0'"
verifier "port MQTT en clair 1883 interdit dans le tunnel" refus dx edge nc -z -w 2 10.10.30.10 1883
verifier "la passerelle ne peut PAS joindre broker1 directement" refus dx edge nc -z -w 2 10.10.30.11 8883

titre "Ce que voit le pare-feu : seulement de l'UDP 51820 avec DSCP EF"
dxd edge bash -c 'for i in $(seq 20); do mosquitto_pub -h 10.10.30.10 -p 8883 --cafile /gl3/certs-test/ca.crt --cert /gl3/certs-test/sonde_latence.crt --key /gl3/certs-test/sonde_latence.key -t test/tunnel -m x -q 1; sleep 0.1; done'
dx fw timeout 4 tcpdump -n -v -i eth1.20 -c 20 src host 10.10.20.10 2>/dev/null > /tmp/cap_fw.txt
cat /tmp/cap_fw.txt | grep -E "^[0-9]" | head -3 | sed 's/^/    /'
verifier "paquets de la passerelle = UDP 51820 uniquement" ok bash -c \
  "grep -E '^[0-9]' /tmp/cap_fw.txt | grep -q . && ! grep -E '^[0-9]' /tmp/cap_fw.txt | grep -v -q 'UDP'"
verifier "étiquette DSCP EF (tos 0xb8) visible" ok grep -q "tos 0xb8" /tmp/cap_fw.txt
bilan
