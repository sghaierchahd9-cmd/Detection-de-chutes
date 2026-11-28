#!/bin/bash
# Test de Suricata (P4, tâche 6) : on attaque depuis le nœud "attaquant"
# (UNIQUEMENT dans ce labo isolé) et on vérifie les alertes dans eve.json.
# eve.json est aussi visible sur le PC : reseau/containerlab/logs/suricata/eve.json
cd "$(dirname "$0")" && source ./lib.sh
EVE=/var/log/suricata/eve.json

# On ne regarde que les alertes apparues PENDANT ce test
DEPART=$(( $(dx fw bash -c "cat $EVE 2>/dev/null | wc -l") + 1 ))
a_alerte() { dx fw bash -c "tail -n +$DEPART $EVE | grep -q '\"signature_id\":$1'"; }

ATT_IP=$(dx attaquant ip -4 -o addr show eth1 | awk '{print $4}' | cut -d/ -f1)
[ -n "$ATT_IP" ] || { echo "attaquant sans adresse : lancer d'abord test_dhcp_dns.sh"; exit 1; }
echo "Attaquant : $ATT_IP"
# Certaines règles n'alertent qu'une fois par 10 s et par source (anti-inondation du
# journal) : on attend 11 s pour ne pas être masqué par un test lancé juste avant.
sleep 11

titre "1. Scan de ports nmap -> sid 9000001"
dx attaquant nmap -sS -T4 -Pn -p 1-300 10.10.30.11 >/dev/null 2>&1
sleep 3
verifier "alerte 'Scan de ports' dans eve.json" ok a_alerte 9000001

titre "2. Flood de connexions MQTT -> sid 9000002 / 9000004"
dx attaquant bash -c 'for i in $(seq 1 60); do nc -z -w 1 10.10.30.11 8883 & done; wait' >/dev/null 2>&1
sleep 3
verifier "alerte 'Flood MQTT'"                 ok a_alerte 9000002
verifier "alerte 'MQTT hors tunnel'"          ok a_alerte 9000004

titre "3. MQTT en clair sur 1883 -> sid 9000003"
dx attaquant nc -z -w 1 10.10.30.11 1883 >/dev/null 2>&1
sleep 3
verifier "alerte 'MQTT en clair'"             ok a_alerte 9000003

titre "Dernières alertes (format lu par P3)"
dx fw bash -c "grep '\"event_type\":\"alert\"' $EVE | tail -n 3" > /tmp/alertes_gl3.json
python3 - <<'PY'
import json
for ligne in open("/tmp/alertes_gl3.json"):
    e = json.loads(ligne); a = e["alert"]
    print("  %s  %s -> %s:%s  sid=%s  %s" % (e["timestamp"], e["src_ip"], e["dest_ip"],
          e.get("dest_port"), a["signature_id"], a["signature"]))
PY
bilan
