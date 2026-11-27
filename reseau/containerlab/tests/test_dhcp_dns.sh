#!/bin/bash
# Test DHCP (Kea) et DNS + DNSSEC (Unbound) — P4, tâche 3
cd "$(dirname "$0")" && source ./lib.sh

titre "DHCP Kea"
ATT_IP=$(dx attaquant ip -4 -o addr show eth1 | awk '{print $4}' | cut -d/ -f1)
echo "  adresse reçue par 'attaquant' : ${ATT_IP:-aucune}"
verifier "attaquant a reçu une adresse du pool 10.10.20.100-199" ok \
    bash -c "[[ '$ATT_IP' =~ ^10\.10\.20\.1[0-9][0-9]$ ]]"
verifier "route par défaut reçue = 10.10.20.1" ok \
    bash -c "docker exec $LAB-attaquant ip route | grep -q 'default via 10.10.20.1'"

titre "DNS interne gl3.lan"
for nom_ip in broker:10.10.30.10 broker1:10.10.30.11 wgsrv:10.10.30.2 passerelle-ch12:10.10.20.10; do
    nom=${nom_ip%%:*}; ip=${nom_ip##*:}
    verifier "$nom.gl3.lan -> $ip" ok \
        bash -c "docker exec $LAB-admin dig +short +time=2 @10.10.40.1 $nom.gl3.lan | grep -qx $ip"
done

titre "DNSSEC (nécessite Internet sur le pare-feu)"
if dx fw dig +short +time=3 +tries=1 @127.0.0.1 isc.org | grep -q .; then
    verifier "isc.org signé -> drapeau 'ad' (réponse authentifiée)" ok \
        bash -c "docker exec $LAB-admin dig +dnssec +time=3 @10.10.40.1 isc.org | grep -E 'flags:.* ad'"
    verifier "dnssec-failed.org (signature cassée exprès) -> SERVFAIL" ok \
        bash -c "docker exec $LAB-admin dig +time=3 @10.10.40.1 dnssec-failed.org | grep -q SERVFAIL"
else
    passer "pas d'accès Internet : DNSSEC non testable"
fi
bilan
