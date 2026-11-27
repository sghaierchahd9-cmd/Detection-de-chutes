#!/bin/bash
# Fonctions partagées par les scripts de démarrage des nœuds du labo.
# GL3_DIR : dossier où les configs sont montées (par défaut /gl3)

GL3_DIR=${GL3_DIR:-/gl3}

log() { echo "[$(date +%H:%M:%S)] [${ROLE:-noeud}] $*"; }

# containerlab branche les câbles (eth1, eth2...) APRÈS le démarrage du
# conteneur : on attend qu'ils existent avant de configurer quoi que ce soit.
attendre_iface() {
    for i in "$@"; do
        for _ in $(seq 1 120); do
            ip link show "$i" >/dev/null 2>&1 && break
            sleep 1
        done
        ip link show "$i" >/dev/null 2>&1 || { log "ERREUR : interface $i absente"; exit 1; }
    done
}

# Coupe l'interface de gestion de containerlab (eth0). Sans ça, deux nœuds
# pourraient se parler par eth0 sans passer par le pare-feu.
couper_mgmt() {
    [ "${GL3_SIM:-0}" = 1 ] && return 0
    ip route del default 2>/dev/null || true
    ip link set eth0 down 2>/dev/null || true
}

# Adresse fixe sur eth1 + route par défaut vers le pare-feu (.1 du VLAN)
conf_ip() {
    ip link set eth1 up
    ip addr replace "$IP" dev eth1
    [ -n "$GW" ] && ip route replace default via "$GW"
    # DNS = Unbound sur le pare-feu
    [ -n "$GW" ] && [ "${GL3_SIM:-0}" != 1 ] && echo "nameserver $GW" > /etc/resolv.conf 2>/dev/null
    log "adresse $IP, passerelle par défaut $GW"
}

garder_vivant() {
    log "prêt"
    [ "${GL3_SIM:-0}" = 1 ] && return 0
    exec sleep infinity
}
