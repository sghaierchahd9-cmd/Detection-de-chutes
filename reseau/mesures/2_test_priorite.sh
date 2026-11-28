#!/bin/bash
# P5 tâche 3 : prouver que la priorité DSCP marche quand le réseau est saturé.
# On sature la sortie de la passerelle avec iperf3 (hors tunnel, non prioritaire)
# et on mesure le ping DANS le tunnel (prioritaire), sans puis avec priorité.
#   sudo ./reseau/mesures/2_test_priorite.sh
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
mkdir -p resultats; R=resultats/$(date +%F_%H%M)_priorite.txt

dx fw nft add element inet gl3 iperf_autorise '{ 10.10.20.10 }'
dx wgsrv pkill iperf3; dxd wgsrv iperf3 -s; sleep 1

essai() {   # $1 = mode qos (sansprio | on)
    dx edge bash /gl3/wireguard/qos/qos.sh "$1" eth1 >/dev/null
    dxd edge iperf3 -c 10.10.30.2 -u -b 30M -t 14          # congestion : 30 Mbit/s > 10 Mbit/s
    sleep 3
    local res; res=$(dx edge ping -q -c 40 -i 0.2 -W 3 10.10.100.2 | tail -2 | tr '\n' ' ')
    sleep 9
    local perte moy max
    perte=$(echo "$res" | grep -oE '[0-9.]+% packet loss' | cut -d% -f1)
    moy=$(echo "$res" | awk -F'/' '{print $5}'); max=$(echo "$res" | awk -F'/' '{print $6}')
    printf "%-22s ping tunnel : moyen %8s ms | max %8s ms | perte %s %%\n" "$1" "$moy" "$max" "$perte"
}
{
  echo "Test de priorité du $(date) — liaison bridée à 10 Mbit/s, congestion iperf3 30 Mbit/s"
  essai sansprio
  essai on
  echo
  echo "Compteurs des classes (1:10 = urgent DSCP EF, 1:20 = reste) :"
  for c in 1:10 1:20; do dx edge tc -s class show dev eth1 classid $c | head -2 | sed 's/^/  /'; done
} | tee "$R"

dx edge bash /gl3/wireguard/qos/qos.sh on eth1 >/dev/null
dx wgsrv pkill iperf3
dx fw nft delete element inet gl3 iperf_autorise '{ 10.10.20.10 }'
echo "résultats : reseau/mesures/$R"
