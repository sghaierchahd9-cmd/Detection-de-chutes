#!/bin/bash
# P5 tâche 7 : dégrader le réseau exprès (Netem) entre la passerelle et les serveurs
# et voir jusqu'où le système tient. La dégradation est appliquée sur le pare-feu
# (sorties eth1.20 et eth1.30 = les deux sens).
#   sudo ./reseau/mesures/4_pannes_netem.sh campagne      -> tous les scénarios + bilan
#   sudo ./reseau/mesures/4_pannes_netem.sh retard|perte5|perte20|coupure|normal
# Nécessite le module noyau sch_netem (voir README P5, prérequis).
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
mkdir -p resultats

appliquer() {  # $1 = paramètres netem ou "normal"
    for i in eth1.20 eth1.30; do
        dx fw tc qdisc del dev $i root 2>/dev/null
        [ "$1" = normal ] || dx fw tc qdisc add dev $i root netem $1
    done
}

scenario() {   # $1 nom, $2 paramètres netem
    titre "Scénario $1 : netem $2"
    appliquer "$2"
    dx edge python3 /gl3/mesures/sonde_latence.py --hote 10.10.30.10 --port 8883 --duree 20 --periode 0.5 \
        | grep -E "BILAN|RTT|transport" | sed 's/^/  /'
    appliquer normal
}

case "${1:-campagne}" in
    retard)  appliquer "delay 100ms 20ms" ; echo "retard 100 ms ± 20 ms appliqué" ;;
    perte5)  appliquer "loss 5%"          ; echo "perte 5 % appliquée" ;;
    perte20) appliquer "loss 20%"         ; echo "perte 20 % appliquée" ;;
    coupure) appliquer "loss 100%"        ; echo "coupure totale appliquée (normal pour réparer)" ;;
    normal)  appliquer normal             ; echo "réseau normal" ;;
    campagne)
        R=resultats/$(date +%F_%H%M)_netem.txt
        {
          scenario "référence"    "delay 0ms"
          scenario "retard"       "delay 100ms 20ms"
          scenario "perte 5 %"    "loss 5%"
          scenario "perte 20 %"   "loss 20%"
          titre "Coupure totale de 15 s pendant un envoi d'alertes (file + QoS 1)"
          docker exec $LAB-edge python3 /gl3/mesures/test_bascule.py --hote 10.10.30.10 --port 8883 \
              --duree 30 --debit 5 > resultats/coupure.txt 2>&1 &
          P=$!; sleep 9; appliquer "loss 100%"; echo "  t=8s coupure"; sleep 15
          appliquer normal; echo "  t=23s réseau rétabli"; wait $P
          sed -n '/RÉSULTAT/,$p' resultats/coupure.txt | sed 's/^/  /'
        } | tee "$R"
        echo "résultats : reseau/mesures/$R" ;;
    *) echo "usage : $0 campagne|retard|perte5|perte20|coupure|normal" ;;
esac
