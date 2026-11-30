#!/usr/bin/env bash
set -Eeuo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLAB_DIR="$REPO_DIR/reseau/containerlab"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E bash "$0" "$@"; fi
docker info >/dev/null 2>&1 || { echo 'Docker natif ne tourne pas ; rien à arrêter.'; exit 0; }
cd "$CLAB_DIR"
clear_lab_quarantines() {
  if [[ "$(docker inspect -f '{{.State.Running}}' gl3-agent-isolement 2>/dev/null || true)" != true ]]; then
    return 0
  fi
  echo 'Levée des quarantaines P4 enregistrées avant l’arrêt…'
  # Use P4's authenticated local API so cleared entries are also removed from
  # persistent state. The API token stays inside the container environment.
  docker exec -i gl3-agent-isolement python - <<'PY'
import json
import os
from urllib.request import Request, urlopen

token = os.environ.get("ISOLEMENT_API_TOKEN", "")
if not token:
    raise SystemExit("Jeton API P4 absent : arrêt annulé pour préserver les quarantaines.")

base = "http://127.0.0.1:8090"
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
with urlopen(Request(base + "/isoles", headers=headers), timeout=8) as response:
    quarantines = json.load(response)

for ip, info in quarantines.items():
    ordre = {"ip": ip, "equipement": info.get("equipement"), "raison": "arret_propre"}
    with urlopen(Request(base + "/lever", data=json.dumps(ordre).encode(),
                         headers=headers, method="POST"), timeout=12) as response:
        resultat = json.load(response)
    if resultat.get("resultat") != "ok":
        raise SystemExit(f"Échec de levée pour {ip} : arrêt annulé.")
    print(f"Quarantaine levée : {ip}")

if not quarantines:
    print("Aucune quarantaine active.")
PY
}
clear_lab_quarantines
echo 'Arrêt des agents P1–P7…'
docker compose --profile vision -p gl3-p5-agents -f docker-compose.agents.yml down --remove-orphans || true
echo 'Destruction du labo Containerlab…'
if containerlab inspect -t gl3.clab.yml >/dev/null 2>&1; then
  containerlab destroy -t gl3.clab.yml --cleanup
else
  echo 'Le labo Containerlab est déjà arrêté.'
fi
echo 'Projet arrêté. Le moteur Docker global reste démarré.'
