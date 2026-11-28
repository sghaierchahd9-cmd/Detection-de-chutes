#!/bin/bash
# P5 tâche 5 : vérifier que le TLS/mTLS reste de bout en bout à travers HAProxy.
#   sudo ./reseau/haproxy/tests/test_tls_bout_en_bout.sh
cd "$(dirname "$0")" && source ../../containerlab/tests/lib.sh
C=/gl3/certs-test

titre "Le certificat reçu par la passerelle est celui du BROKER (HAProxy ne déchiffre pas)"
dx edge bash -c "openssl s_client -connect 10.10.30.10:8883 -CAfile $C/ca.crt \
    -cert $C/sonde_latence.crt -key $C/sonde_latence.key -verify_return_error </dev/null 2>/dev/null" > /tmp/tls.txt
grep -E "subject=|Verify return code" /tmp/tls.txt | head -2 | sed 's/^/    /'
verifier "certificat serveur CN=broker"     ok grep -q "subject=CN *= *broker" /tmp/tls.txt
verifier "chaîne de confiance valide (0)"   ok grep -q "Verify return code: 0" /tmp/tls.txt

titre "mTLS : le broker exige un certificat client"
verifier "publication AVEC certificat client" ok dx edge mosquitto_pub -h 10.10.30.10 -p 8883 \
    --cafile $C/ca.crt --cert $C/sonde_latence.crt --key $C/sonde_latence.key -t test/tls -m ok -q 1
verifier "publication SANS certificat client" refus dx edge mosquitto_pub -h 10.10.30.10 -p 8883 \
    --cafile $C/ca.crt -t test/tls -m non -q 1
bilan
