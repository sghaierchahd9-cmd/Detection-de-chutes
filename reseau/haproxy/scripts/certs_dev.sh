#!/bin/bash
# Certificats de TEST (P5) pour vérifier que HAProxy garde le mTLS de bout en bout,
# en attendant les vrais certificats de P7 (scripts/gen_certs.sh).
# Écrit dans reseau/haproxy/certs/ (non commité).
set -e
cd "$(dirname "$0")/.."
D=certs; mkdir -p $D; cd $D
[ -f ca.crt ] || openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout ca.key -out ca.crt -subj "/CN=GL3-CA-DE-TEST" 2>/dev/null

# Serveur : le nom/IP utilisé par les clients DOIT être dans le SAN
cat > san.cnf <<CNF
[v3]
subjectAltName = DNS:broker.gl3.lan, DNS:mosquitto, DNS:broker1, DNS:broker2, DNS:localhost, IP:10.10.30.10, IP:10.10.30.11, IP:10.10.30.12, IP:127.0.0.1
CNF
openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -subj "/CN=broker" 2>/dev/null
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 365 \
    -extfile san.cnf -extensions v3 -out server.crt 2>/dev/null

# Clients : CN = nom de l'agent (contrat §2)
for cn in sonde_latence test_bascule isolement; do
    openssl req -newkey rsa:2048 -nodes -keyout $cn.key -out $cn.csr -subj "/CN=$cn" 2>/dev/null
    openssl x509 -req -in $cn.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 365 -out $cn.crt 2>/dev/null
done
rm -f *.csr san.cnf
chmod 644 *.crt *.key   # lisibles par les conteneurs du labo (certificats de TEST uniquement)
echo "certificats de test créés dans reseau/haproxy/certs/"
