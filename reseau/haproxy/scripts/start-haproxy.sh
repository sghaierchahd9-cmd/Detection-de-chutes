#!/bin/bash
# Démarre HAProxy + Keepalived sur un nœud (haproxy1 ou haproxy2) — P5.
# Variables : ROLE IP IFACE ETAT PRIORITE PAIR_IP B1 B2 [VIP]
source "${GL3_DIR:-/gl3}/scripts/commun.sh"
HA=$GL3_DIR/haproxy
VIP=${VIP:-10.10.30.10}
IFACE=${IFACE:-eth1}

if [ "${MODE_COMPOSE:-0}" != 1 ]; then
    attendre_iface "$IFACE"; couper_mgmt; conf_ip
    # Les réponses vers la passerelle (adresse de tunnel 10.10.100.1) passent par le serveur WireGuard
    ip route replace 10.10.100.0/30 via 10.10.30.2
fi

RUN=/run/gl3-$ROLE; mkdir -p "$RUN"
export B1 B2
haproxy -f "$HA/haproxy.cfg" > "$RUN/haproxy.log" 2>&1 &
log "HAProxy lancé (brokers $B1 / $B2)"

sed -e "s|@ROLE@|$ROLE|" -e "s|@ETAT@|$ETAT|" -e "s|@IFACE@|$IFACE|" \
    -e "s|@PRIORITE@|$PRIORITE|" -e "s|@MON_IP@|${IP%/*}|" -e "s|@PAIR_IP@|$PAIR_IP|" \
    -e "s|@VIP@|$VIP|" "$HA/keepalived.conf.tpl" > "$RUN/keepalived.conf"
keepalived -n -l -D -f "$RUN/keepalived.conf" \
    -p "$RUN/keepalived.pid" -r "$RUN/vrrp.pid" -c "$RUN/checkers.pid" > "$RUN/keepalived.log" 2>&1 &
log "Keepalived lancé ($ETAT, priorité $PRIORITE, VIP $VIP)"
garder_vivant
