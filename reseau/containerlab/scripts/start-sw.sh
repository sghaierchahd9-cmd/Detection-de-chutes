#!/bin/bash
# Switch du labo (P4) : un pont Linux avec étiquettes VLAN (802.1Q).
#   eth1        = trunk vers le pare-feu (VLAN 20, 30, 40, 99 étiquetés)
#   eth2..eth10 = ports d'accès (un seul VLAN, non étiqueté)
# Les ports "isole" ne peuvent pas se parler entre eux (micro-segmentation) :
# ils ne joignent que le trunk, donc tout passe par le pare-feu.
ROLE=sw
source "$(dirname "$0")/commun.sh"

TRUNK=eth1
#        port   VLAN  option   équipement
PORTS="  eth2   20    isole    edge
         eth3   20    isole    attaquant
         eth4   30    -        wgsrv
         eth5   30    -        broker1
         eth6   30    -        broker2
         eth7   30    -        haproxy1
         eth8   30    -        haproxy2
         eth9   40    isole    admin
         eth10  30    -        supervision"

attendre_iface $TRUNK $(echo "$PORTS" | awk '{print $1}')
couper_mgmt

# Pont avec filtrage VLAN ; vlan_default_pvid 0 = aucun port dans le VLAN 1
ip link add br0 type bridge vlan_filtering 1 vlan_default_pvid 0 2>/dev/null || true
ip link set br0 up

ip link set $TRUNK master br0 up
for v in 20 30 40 99; do bridge vlan add dev $TRUNK vid $v; done

echo "$PORTS" | while read -r port vlan opt equip; do
    [ -z "$port" ] && continue
    ip link set "$port" master br0 up
    bridge vlan add dev "$port" vid "$vlan" pvid untagged
    [ "$opt" = isole ] && bridge link set dev "$port" isolated on
    log "$port -> VLAN $vlan ($equip) ${opt/-/}"
done

garder_vivant
