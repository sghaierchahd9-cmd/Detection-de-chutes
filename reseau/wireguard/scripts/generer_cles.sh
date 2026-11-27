#!/bin/bash
# Génère les clés WireGuard et les fichiers wg0.conf des deux bouts du tunnel.
#   bash generer_cles.sh labo   -> pour le labo containerlab de P4 (par défaut)
#   bash generer_cles.sh banc   -> pour le banc d'essai à 2 conteneurs (travail seul)
# Les clés privées vont dans cles/ et generated/ : NE JAMAIS les commiter.
set -e
cd "$(dirname "$0")/.."
MODE=${1:-labo}

wgc() {   # utilise "wg" du PC, sinon celui de l'image du labo
    if command -v wg >/dev/null; then wg "$@"
    else docker run --rm -i gl3/reseau-node:1.0 wg "$@"; fi
}

mkdir -p cles && chmod 700 cles
umask 077
if [ ! -f cles/edge.key ]; then
    wgc genkey > cles/edge.key
    wgc genkey > cles/wgsrv.key
    wgc genpsk > cles/psk.key
    chmod 600 cles/*.key
    echo "nouvelles clés créées dans reseau/wireguard/cles/"
fi
wgc pubkey < cles/edge.key  > cles/edge.pub
wgc pubkey < cles/wgsrv.key > cles/wgsrv.pub

case "$MODE" in
    labo) ENDPOINT=10.10.30.2;  ALLOWED="10.10.100.0/30, 10.10.30.10/32" ;;
    banc) ENDPOINT=172.31.0.20; ALLOWED="10.10.100.0/30" ;;
    *) echo "mode inconnu : $MODE (labo|banc)"; exit 1 ;;
esac

rendre() {  # modèle -> fichier
    sed -e "s|@EDGE_PRIV@|$(cat cles/edge.key)|" -e "s|@EDGE_PUB@|$(cat cles/edge.pub)|" \
        -e "s|@SRV_PRIV@|$(cat cles/wgsrv.key)|" -e "s|@SRV_PUB@|$(cat cles/wgsrv.pub)|" \
        -e "s|@PSK@|$(cat cles/psk.key)|" -e "s|@SRV_ENDPOINT@|$ENDPOINT|" \
        -e "s|@EDGE_ALLOWED@|$ALLOWED|" "$1" > "$2"
    chmod 644 "$2"   # lisible par les conteneurs (copié en 600 au démarrage)
}
mkdir -p "generated/$MODE/edge" "generated/$MODE/wgsrv"
rendre modeles/edge-wg0.conf.tpl  "generated/$MODE/edge/wg0.conf"
rendre modeles/wgsrv-wg0.conf.tpl "generated/$MODE/wgsrv/wg0.conf"
echo "configs écrites : reseau/wireguard/generated/$MODE/{edge,wgsrv}/wg0.conf"
