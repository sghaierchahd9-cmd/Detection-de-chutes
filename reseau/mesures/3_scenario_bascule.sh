#!/bin/bash
# P5 tâche 6 : tests de basculement dans le labo.
#   A) panne du broker actif        B) panne du HAProxy qui porte la VIP
# Le test tourne SUR la passerelle (à travers le tunnel, comme une vraie alerte).
#   sudo ./reseau/mesures/3_scenario_bascule.sh [A|B|tout]
cd "$(dirname "$0")" && source ../containerlab/tests/lib.sh
mkdir -p resultats
QUI=${1:-tout}

qui_a_la_vip() {
    for h in haproxy1 haproxy2; do
        dx $h ip -4 addr show eth1 | grep -q 10.10.30.10 && echo $h
    done
}

lancer_test() {  # $1 = nom ; la panne est provoquée depuis ici pendant que le test tourne
    dx haproxy1 mosquitto_sub -h 10.10.30.12 -p 8883 \
        --cafile /gl3/haproxy/certs/ca.crt --cert /gl3/haproxy/certs/test_bascule.crt \
        --key /gl3/haproxy/certs/test_bascule.key -i test_bascule_sub -c -q 1 -t test/bascule -W 2 >/dev/null 2>&1
    docker exec $LAB-edge python3 /gl3/mesures/test_bascule.py --hote 10.10.30.10 --port 8883 \
        --duree 40 --debit 10 > "resultats/bascule_$1.txt" 2>&1 &
    PID_TEST=$!
}

scenario_A() {
    titre "A) Panne du broker1 à t=10 s, retour à t=25 s"
    echo "  VIP portée par : $(qui_a_la_vip)"
    lancer_test A_broker
    sleep 11; echo "  t=10s  PANNE : arrêt de mosquitto sur broker1"
    dx broker1 pkill -x mosquitto
    sleep 15; echo "  t=25s  RETOUR : broker1 redémarré"
    dxd broker1 bash -c 'mosquitto -c /run/gl3-broker1/mosquitto.conf >> /run/gl3-broker1/mosquitto.log 2>&1'
    wait "$PID_TEST"; cat resultats/bascule_A_broker.txt | sed -n '/RÉSULTAT/,$p'
}

scenario_B() {
    titre "B) Panne du HAProxy qui porte la VIP à t=10 s, retour à t=25 s"
    local h; h=$(qui_a_la_vip); echo "  VIP portée par : $h"
    lancer_test B_haproxy
    sleep 11; echo "  t=10s  PANNE : arrêt de HAProxy sur $h"
    dx "$h" pkill -x haproxy
    sleep 3; echo "  VIP maintenant sur : $(qui_a_la_vip)"
    sleep 12; echo "  t=25s  RETOUR : HAProxy redémarré sur $h"
    dxd "$h" bash -c "B1=10.10.30.11 B2=10.10.30.12 haproxy -f /gl3/haproxy/haproxy.cfg >> /run/gl3-$h/haproxy.log 2>&1"
    wait "$PID_TEST"; sed -n '/RÉSULTAT/,$p' resultats/bascule_B_haproxy.txt
    sleep 3; echo "  VIP à la fin : $(qui_a_la_vip)"
}

case "$QUI" in
    A) scenario_A ;;
    B) scenario_B ;;
    *) scenario_A; sleep 5; scenario_B ;;
esac
echo; echo "détails : reseau/mesures/resultats/bascule_*.txt"
