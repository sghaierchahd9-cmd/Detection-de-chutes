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
# Containerlab peut créer eth1 avant d'avoir raccordé son pair côté switch.
# Attendre le carrier pour que les sous-interfaces VLAN soient créées après
# l'établissement effectif du trunk.
for _ in $(seq 1 120); do
    ip -o link show eth1 | grep -q LOWER_UP && break
    sleep 1
done
ip -o link show eth1 | grep -q LOWER_UP \
    || { log "ERREUR : trunk eth1 sans carrier"; exit 1; }

# 1) Une sous-interface par VLAN sur le trunk (eth1.20 = VLAN 20, etc.)
for v in 20 30 40 99; do
    if [ "${GL3_SIM:-0}" != 1 ] && ! ip link show "eth1.$v" >/dev/null 2>&1; then
        # The veth can report carrier just before the VLAN device is ready in
        # the recreated Containerlab namespace. Retry rather than continuing
        # with missing gateways (which also prevents Kea from starting).
        for _ in $(seq 1 60); do
            ip link add link eth1 name "eth1.$v" type vlan id "$v" 2>/dev/null && break
            ip link show "eth1.$v" >/dev/null 2>&1 && break
            sleep 1
        done
    fi
    ip link show "eth1.$v" >/dev/null 2>&1 \
        || { log "ERREUR : interface VLAN eth1.$v absente"; exit 1; }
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

# Expose les tableaux à Windows uniquement sur le loopback du poste.
python3 "$GL3_DIR/scripts/ui-proxy.py" > /var/log/ui-proxy.log 2>&1 &
log "Proxy local des tableaux démarré (ports hôte 18080, 13000, 19090)"

garder_vivant
