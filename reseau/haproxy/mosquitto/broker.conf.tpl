# Broker Mosquitto (P5, d'après la configuration de P6) — modèle commun aux 2 brokers.
# @DATA@ @CERTS@ remplacés au démarrage par scripts/start-broker.sh
per_listener_settings false
persistence true
persistence_location @DATA@/
log_dest stdout
log_type error
log_type warning
log_type notice
log_type information
# Les tests de santé de HAProxy ouvrent une connexion par seconde : on ne les journalise pas
connection_messages false

# DEV : anonyme autorisé sur 1883. P7 : allow_anonymous false + ACL + suppression de 1883
allow_anonymous true
listener 1883

# --- TLS DEBUT (supprimé automatiquement si les certificats sont absents)
listener 8883
cafile @CERTS@/ca.crt
certfile @CERTS@/server.crt
keyfile @CERTS@/server.key
require_certificate true
use_identity_as_username true
# --- TLS FIN
