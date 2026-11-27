#!/bin/bash
# P5 tâches 1 et 2 : mesures de RÉFÉRENCE (sans tunnel) puis AVEC tunnel,
# pour connaître le « coût » de WireGuard (latence et débit).
#   sudo ./reseau/mesures/1_reference_et_cout_wg.sh
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
mkdir -p resultats; R=resultats/$(date +%F_%H%M)_reference_cout_wg.txt

dx fw nft add element inet gl3 iperf_autorise '{ 10.10.20.10 }'   # ouvre le flux de test
dx edge bash /gl3/wireguard/qos/qos.sh off eth1 >/dev/null         # mesure brute, sans bridage
dx wgsrv pkill iperf3; dxd wgsrv iperf3 -s; sleep 1

mesurer() {  # $1 = libellé, $2 = IP cible
    local png tcp udp
    png=$(dx edge ping -q -c 30 -i 0.2 "$2" | tail -1 | awk -F'/' '{print $5}')
    tcp=$(dx edge iperf3 -c "$2" -t 6 -J | python3 -c 'import sys,json;print(round(json.load(sys.stdin)["end"]["sum_received"]["bits_per_second"]/1e6,1))')
    udp=$(dx edge iperf3 -c "$2" -u -b 5M -t 6 -J | python3 -c 'import sys,json;s=json.load(sys.stdin)["end"]["sum"];print("%.3f ms / %.2f %%" % (s["jitter_ms"], s["lost_percent"]))')
    printf "%-28s ping moyen %8s ms | débit TCP %8s Mbit/s | UDP 5M gigue/perte %s\n" "$1" "$png" "$tcp" "$udp"
}
{
  echo "Mesures du $(date)  passerelle 10.10.20.10 -> serveur WireGuard"
  mesurer "SANS tunnel (10.10.30.2)"  10.10.30.2
  mesurer "AVEC tunnel (10.10.100.2)" 10.10.100.2
  echo "Surcoût WireGuard : en-têtes +60 octets par paquet (IP+UDP+WireGuard), MTU 1420."
} | tee "$R"

dx wgsrv pkill iperf3
dx edge bash /gl3/wireguard/qos/qos.sh on eth1 >/dev/null
dx fw nft delete element inet gl3 iperf_autorise '{ 10.10.20.10 }'
echo "résultats : reseau/mesures/$R"
