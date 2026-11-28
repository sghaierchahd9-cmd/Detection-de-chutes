#!/bin/bash
# P5 tâches 8 et 10 : captures à ouvrir dans Wireshark (fichiers .pcap).
# On capture au même moment à 4 endroits pendant que la sonde envoie des messages :
#   1_edge_eth1.pcap   : sortie de la passerelle -> seulement de l'UDP 51820 chiffré, DSCP EF
#   2_fw_vlan20.pcap   : ce que voit le pare-feu  -> idem (il ne peut pas lire l'alerte)
#   3_wgsrv_wg0.pcap   : sortie du tunnel         -> TCP 1883/8883 (MQTT / TLS) en clair côté tunnel
#   4_haproxy_eth1.pcap: HAProxy -> broker        -> le TLS n'est PAS déchiffré (même poignée de main)
#   sudo ./reseau/mesures/5_captures_wireshark.sh
# Fichiers : reseau/containerlab/captures/   Filtres Wireshark utiles :
#   udp.port == 51820      ip.dsfield.dscp == 46      mqtt      tls.handshake
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
H=$(for h in haproxy1 haproxy2; do dx $h ip -4 addr show eth1 | grep -q 10.10.30.10 && echo $h; done)
dxd edge  timeout 15 tcpdump -n -i eth1 -w /captures/1_edge_eth1.pcap
dxd fw    timeout 15 tcpdump -n -i eth1.20 -w /captures/2_fw_vlan20.pcap
dxd wgsrv timeout 15 tcpdump -n -i wg0 -w /captures/3_wgsrv_wg0.pcap
dxd "$H"  timeout 15 tcpdump -n -i eth1 -w /captures/4_haproxy_eth1.pcap
sleep 1
dx edge python3 /gl3/mesures/sonde_latence.py --hote 10.10.30.10 --duree 6 --periode 0.5 | tail -3
if dx edge test -f /gl3/certs-test/sonde_latence.crt; then
    dx edge python3 /gl3/mesures/sonde_latence.py --hote 10.10.30.10 --port 8883 --duree 4 \
        --ca /gl3/certs-test/ca.crt --cert /gl3/certs-test/sonde_latence.crt --cle /gl3/certs-test/sonde_latence.key | tail -2
fi
sleep 10
ls -la ../containerlab/captures/*.pcap
