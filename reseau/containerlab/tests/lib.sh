#!/bin/bash
# Petites fonctions communes aux tests du labo.
LAB=${LAB:-clab-gl3}
PASS=0; FAIL=0; SKIP=0

dx()  { docker exec "$LAB-$1" "${@:2}"; }        # lance une commande dans un nœud
dxd() { docker exec -d "$LAB-$1" "${@:2}"; }     # idem, en arrière-plan

titre() { echo; echo "=== $* ==="; }

# verifier "description" ok|refus commande...
verifier() {
    local nom=$1 attendu=$2; shift 2
    local obtenu=refus
    "$@" >/dev/null 2>&1 && obtenu=ok
    if [ "$obtenu" = "$attendu" ]; then
        printf "  [PASS] %-60s attendu=%-5s obtenu=%s\n" "$nom" "$attendu" "$obtenu"; PASS=$((PASS+1))
    else
        printf "  [FAIL] %-60s attendu=%-5s obtenu=%s\n" "$nom" "$attendu" "$obtenu"; FAIL=$((FAIL+1))
    fi
}
passer() { printf "  [SKIP] %s\n" "$*"; SKIP=$((SKIP+1)); }

# tcp SRC IP PORT : connexion TCP possible ? (2 s max)
tcp() { dx "$1" nc -z -w 2 "$2" "$3"; }

# Ouvre / ferme un faux service TCP sur un nœud (pour tester un flux)
ecouter()   { dxd "$1" nc -lk "$2"; }
arreter_ecoute() { dx "$1" pkill -f "nc -lk" 2>/dev/null || true; }

bilan() {
    echo
    echo "Bilan : $PASS réussis, $FAIL échoués, $SKIP ignorés"
    [ "$FAIL" = 0 ]
}
