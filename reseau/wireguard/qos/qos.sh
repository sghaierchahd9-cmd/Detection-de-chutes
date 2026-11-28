#!/bin/bash
# Priorité des alertes (P5) : étiquette DSCP + file d'attente prioritaire (tc).
#
#   qos.sh on       IFACE   -> DSCP EF sur le tunnel + file prioritaire   (normal)
#   qos.sh sansprio IFACE   -> même limite de débit mais UNE seule file    (comparaison)
#   qos.sh off      IFACE   -> tout enlever
#   qos.sh etat     IFACE   -> afficher règles et compteurs
#
# Pourquoi tout le tunnel est prioritaire ? Le tunnel ne transporte QUE des
# messages MQTT (alertes, heartbeats). Le reste (mises à jour, tests iperf3)
# passe hors du tunnel. WireGuard ne recopie pas le DSCP du paquet intérieur
# vers le paquet extérieur : on étiquette donc le paquet UDP extérieur (51820).
#
# DEBIT_MBIT : débit de la liaison en Mbit/s (défaut 10). On bride juste en
# dessous du vrai débit pour que la file d'attente se forme ICI, où on décide
# de l'ordre de passage.
MODE=${1:-etat}; IF=${2:-eth1}; D=$(( ${DEBIT_MBIT:-10} * 1000 ))   # en kbit/s

dscp_on() {
    nft -f - <<NFT
table ip qos_gl3
delete table ip qos_gl3
table ip qos_gl3 {
    chain sortie {
        type filter hook output priority mangle; policy accept;
        udp dport 51820 ip dscp set ef counter
        udp sport 51820 ip dscp set ef counter
    }
}
NFT
}

tc_racine() {
    tc qdisc del dev "$IF" root 2>/dev/null
    tc qdisc add dev "$IF" root handle 1: htb default 20
    tc class add dev "$IF" parent 1: classid 1:1 htb rate ${D}kbit
}

case "$MODE" in
    on)
        dscp_on; tc_racine
        # 1:10 urgent : 20 % garantis, peut tout prendre, servi EN PREMIER (prio 0)
        tc class add dev "$IF" parent 1:1 classid 1:10 htb rate $((D/5))kbit ceil ${D}kbit prio 0
        # 1:20 le reste : 80 % garantis, passe après
        tc class add dev "$IF" parent 1:1 classid 1:20 htb rate $((D*4/5))kbit ceil ${D}kbit prio 1
        tc qdisc add dev "$IF" parent 1:10 handle 10: pfifo limit 100
        tc qdisc add dev "$IF" parent 1:20 handle 20: pfifo limit 1000
        # DSCP EF (46) = octet TOS 0xb8 (masque 0xfc) -> classe urgente
        tc filter add dev "$IF" parent 1: protocol ip prio 1 u32 match ip dsfield 0xb8 0xfc flowid 1:10
        echo "QoS ON sur $IF : DSCP EF + file prioritaire (${DEBIT_MBIT:-10} Mbit/s)"
        ;;
    sansprio)
        dscp_on; tc_racine
        tc class add dev "$IF" parent 1:1 classid 1:20 htb rate ${D}kbit ceil ${D}kbit prio 1
        tc qdisc add dev "$IF" parent 1:20 handle 20: pfifo limit 1000
        echo "QoS SANS PRIORITÉ sur $IF : une seule file (${DEBIT_MBIT:-10} Mbit/s)"
        ;;
    off)
        tc qdisc del dev "$IF" root 2>/dev/null
        nft delete table ip qos_gl3 2>/dev/null
        echo "QoS OFF sur $IF"
        ;;
    etat)
        nft list table ip qos_gl3 2>/dev/null || echo "(pas de marquage DSCP)"
        tc -s class show dev "$IF"
        tc filter show dev "$IF"
        ;;
    *) echo "usage : $0 on|sansprio|off|etat IFACE"; exit 1 ;;
esac
