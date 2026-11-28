#!/bin/bash
# Monte le tunnel WireGuard dans un nœud (appelé au démarrage de edge et wgsrv).
#   bash monter_tunnel.sh edge|wgsrv
ROLE=$1
GL3_DIR=${GL3_DIR:-/gl3}
WG=$GL3_DIR/wireguard
CONF=$WG/generated/${WG_MODE:-labo}/$ROLE/wg0.conf
[ -f "$CONF" ] || { echo "[$ROLE] $CONF absent : lancer reseau/wireguard/scripts/generer_cles.sh"; exit 1; }

mkdir -p /etc/wireguard
install -m 600 "$CONF" /etc/wireguard/wg0.conf
wg-quick down wg0 >/dev/null 2>&1
wg-quick up wg0 || exit 1

if [ "$ROLE" = wgsrv ]; then
    # Sortie du tunnel : la passerelle ne peut joindre QUE la VIP du broker
    nft -f "$WG/scripts/wgsrv-filtre.nft"
    # Les réponses du broker vers 10.10.100.1 reviennent par ici
    sysctl -qw net.ipv4.ip_forward=1 2>/dev/null || true
fi
echo "[$ROLE] tunnel wg0 monté : $(ip -br addr show wg0 | awk '{print $3}')"
