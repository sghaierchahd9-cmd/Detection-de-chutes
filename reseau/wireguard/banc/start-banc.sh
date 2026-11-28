#!/bin/bash
# Démarrage d'un conteneur du banc d'essai P5 : tunnel + (côté edge) QoS
ROLE=$1
bash /gl3/wireguard/scripts/monter_tunnel.sh "$ROLE"
if [ "$ROLE" = wgsrv ]; then
    iperf3 -s -D                                   # serveur de mesure
else
    bash /gl3/wireguard/qos/qos.sh on eth0         # priorité sur la sortie de la passerelle
fi
exec sleep infinity
