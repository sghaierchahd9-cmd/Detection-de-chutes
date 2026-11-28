#!/bin/bash
# Pare-feu / routeur du labo (P4).
# Joue le rôle d'OPNsense : routage entre VLAN, filtrage nftables (refus par
# défaut), DHCP (Kea), DNS + DNSSEC (Unbound), IDS (Suricata), NAT vers Internet.
ROLE=fw
source "$(dirname "$0")/commun.sh"
FW=$GL3_DIR/fw

attendre_iface eth1
sysctl -qw net.ipv4.ip_forward=1 2>/dev/null || true
ip link set eth1 up

# 1) Une sous-interface par VLAN sur le trunk (eth1.20 = VLAN 20, etc.)
for v in 20 30 40 99; do
    if [ "${GL3_SIM:-0}" != 1 ]; then
        ip link add link eth1 name "eth1.$v" type vlan id "$v" 2>/dev/null || true
    fi
    ip link set "eth1.$v" up
    ip addr replace "10.10.$v.1/24" dev "eth1.$v"     # le pare-feu = .1 de chaque VLAN
done
log "VLAN 20/30/40/99 configurés (10.10.X.1)"

# 2) Règles du pare-feu (refus par défaut + matrice des flux)
nft -f "$FW/nftables.nft" && log "règles nftables chargées"

# 3) DNS + DNSSEC (Unbound)
mkdir -p /var/lib/unbound
cp -n /usr/share/dns/root.key /var/lib/unbound/root.key 2>/dev/null || true
unbound -c "$FW/unbound.conf" > /var/log/unbound.log 2>&1 &
log "Unbound lancé"

# 4) DHCP (Kea) pour les VLAN 20 et 40
mkdir -p /run/kea /var/lib/kea
kea-dhcp4 -c "$FW/kea-dhcp4.conf" > /var/log/kea.log 2>&1 &
log "Kea DHCP lancé"

# 5) IDS Suricata : écoute le trunk, écrit eve.json pour P3
#    -k none : ignore les sommes de contrôle (fausses sur les interfaces virtuelles)
mkdir -p /var/log/suricata
suricata -c /etc/suricata/suricata.yaml -S "$FW/suricata/local.rules" \
         --af-packet="${SURICATA_IFACE:-eth1}" -l /var/log/suricata -k none \
         > /var/log/suricata/suricata.out 2>&1 &
log "Suricata lancé (eve.json dans /var/log/suricata)"

garder_vivant
