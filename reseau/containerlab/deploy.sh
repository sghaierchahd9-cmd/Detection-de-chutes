#!/bin/bash
# Démarre TOUT le labo réseau en une commande :  sudo ./deploy.sh
# (construit l'image, génère clés WireGuard et certificats de test si absents,
#  puis lance containerlab)
set -e
cd "$(dirname "$0")"
RESEAU=$(cd .. && pwd)

[ "$(id -u)" = 0 ] || { echo "Lance avec sudo : sudo ./deploy.sh"; exit 1; }
command -v containerlab >/dev/null || { echo "containerlab absent : voir reseau/README.md §1"; exit 1; }

echo "== 1. Modules du noyau (VLAN, WireGuard, files d'attente, netem)"
for m in 8021q wireguard sch_htb sch_netem; do
    modprobe "$m" 2>/dev/null && echo "   $m OK" || echo "   $m indisponible (voir README, Dépannage)"
done
# Rend visibles les journaux "GL3-REFUS" du pare-feu dans : sudo dmesg -w
sysctl -qw net.netfilter.nf_log_all_netns=1 || true

echo "== 2. Image gl3/reseau-node:1.0"
if ! docker image inspect gl3/reseau-node:1.0 >/dev/null 2>&1; then
    docker build -t gl3/reseau-node:1.0 "$RESEAU/images/node"
else
    echo "   déjà construite (pour reconstruire : docker rmi gl3/reseau-node:1.0)"
fi

echo "== 3. Clés WireGuard (P5)"
[ -f "$RESEAU/wireguard/generated/labo/edge/wg0.conf" ] \
    && echo "   déjà générées" \
    || bash "$RESEAU/wireguard/scripts/generer_cles.sh" labo

echo "== 4. Certificats TLS de test des brokers (en attendant ceux de P7)"
[ -f "$RESEAU/haproxy/certs/server.crt" ] \
    && echo "   déjà présents" \
    || bash "$RESEAU/haproxy/scripts/certs_dev.sh"

mkdir -p logs/suricata captures
echo "== 5. containerlab deploy"
containerlab deploy -t gl3.clab.yml --reconfigure

echo "== 6. Attente du démarrage des services (20 s)"
sleep 20
docker exec clab-gl3-haproxy1 ip -br addr show eth1 || true
echo
echo "Labo prêt. Tests :  sudo ./tests/tout_tester.sh"
