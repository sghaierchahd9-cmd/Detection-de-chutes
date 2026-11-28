#!/bin/bash
# Lance tous les tests NON destructifs du labo (P4 puis P5) et affiche un bilan.
#   sudo ./reseau/containerlab/tests/tout_tester.sh
# (l'isolement, la bascule, la priorité et netem se lancent à part : voir les guides)
cd "$(dirname "$0")"
R=0
for t in ./test_dhcp_dns.sh ./test_flux.sh ./test_suricata.sh \
         ../../wireguard/test_tunnel.sh ../../haproxy/tests/test_tls_bout_en_bout.sh; do
    echo; echo "############ $t"
    bash "$t" || R=1
done
echo; [ $R = 0 ] && echo "TOUS LES TESTS SONT VERTS" || echo "AU MOINS UN TEST A ÉCHOUÉ (voir au-dessus)"
exit $R
