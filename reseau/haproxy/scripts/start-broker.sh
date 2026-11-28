#!/bin/bash
# Démarre un broker Mosquitto (broker1 ou broker2) — P5.
# Labo containerlab : adresse fixe sur eth1.  docker compose : MODE_COMPOSE=1.
source "${GL3_DIR:-/gl3}/scripts/commun.sh"
HA=$GL3_DIR/haproxy

if [ "${MODE_COMPOSE:-0}" != 1 ]; then
    attendre_iface eth1; couper_mgmt; conf_ip
fi

RUN=/run/gl3-$ROLE; DATA=/var/lib/mosquitto/$ROLE; CERTS=/etc/mosquitto/certs-$ROLE
LOG_DIR=/var/log/mosquitto
mkdir -p "$RUN" "$DATA" "$CERTS" "$LOG_DIR"
chown -R mosquitto: "$DATA" 2>/dev/null

# Certificats : copiés pour que l'utilisateur "mosquitto" puisse lire la clé.
# Priorité aux certificats de P7 (certs/ à la racine), sinon ceux de test.
SRC=""
for d in "$GL3_DIR/certs" "$HA/certs"; do [ -f "$d/server.crt" ] && { SRC=$d; break; }; done
CONF=$RUN/mosquitto.conf
sed -e "s|@DATA@|$DATA|" -e "s|@CERTS@|$CERTS|" -e "s|@ROLE@|$ROLE|" "$HA/mosquitto/broker.conf.tpl" > "$CONF"
if [ -n "$SRC" ]; then
    cp "$SRC/ca.crt" "$SRC/server.crt" "$SRC/server.key" "$CERTS/"
    chown -R mosquitto: "$CERTS" 2>/dev/null; chmod 600 "$CERTS/server.key"
    log "TLS/mTLS actif sur 8883 (certificats : $SRC)"
else
    log "ERREUR : certificats TLS/mTLS absents ; broker non demarre (aucun repli en clair)"
    exit 1
fi

mosquitto -c "$CONF" > "$RUN/mosquitto.log" 2>&1 &
log "Mosquitto lancé (journal : $RUN/mosquitto.log)"
garder_vivant
