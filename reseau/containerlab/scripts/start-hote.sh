#!/bin/bash
# Démarrage générique des hôtes du labo selon ROLE :
#   camera, attaquant, admin, supervision  (P4)
#   edge, wgsrv                            (P5 : tunnel WireGuard + priorité DSCP)
source "$(dirname "$0")/commun.sh"

case "$ROLE" in
    edge) attendre_iface eth1 eth2 ;;
    *)    attendre_iface eth1 ;;
esac
couper_mgmt

# --- Caméra analogique : aucun réseau IP, juste le câble vers la passerelle
if [ "$ROLE" = camera ]; then
    ip link set eth1 up
    log "caméra analogique : pas d'adresse IP, pas de VLAN"
    garder_vivant; exit 0
fi

# --- Adresse : DHCP (Kea) ou fixe
if [ "${DHCP:-0}" = 1 ]; then
    ip link set eth1 up
    udhcpc -i eth1 -f -t 30 -T 2 > /var/log/udhcpc.log 2>&1 &
    log "demande d'adresse DHCP envoyée (voir /var/log/udhcpc.log)"
else
    conf_ip
fi

# --- Rôles P5
WG=$GL3_DIR/wireguard
case "$ROLE" in
    edge)
        ip link set eth2 up   # côté caméra (analogique)
        bash "$WG/scripts/monter_tunnel.sh" edge || log "tunnel non monté (clés absentes ?)"
        bash "$WG/qos/qos.sh" on eth1 || log "QoS non appliquée"
        ;;
    wgsrv)
        bash "$WG/scripts/monter_tunnel.sh" wgsrv || log "tunnel non monté (clés absentes ?)"
        bash "$WG/qos/qos.sh" on eth1 || log "QoS non appliquée"
        ;;
esac

garder_vivant
