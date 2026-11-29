#!/usr/bin/env bash
set -Eeuo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLAB_DIR="$REPO_DIR/reseau/containerlab"
if [[ "$(id -u)" -ne 0 ]]; then exec sudo -E bash "$0" "$@"; fi
docker info >/dev/null 2>&1 || { echo 'Docker natif ne tourne pas ; rien à arrêter.'; exit 0; }
cd "$CLAB_DIR"
echo 'Arrêt des agents P1–P7…'
docker compose --profile vision -p gl3-p5-agents -f docker-compose.agents.yml down --remove-orphans || true
echo 'Destruction du labo Containerlab…'
if containerlab inspect -t gl3.clab.yml >/dev/null 2>&1; then
  containerlab destroy -t gl3.clab.yml --cleanup
else
  echo 'Le labo Containerlab est déjà arrêté.'
fi
echo 'Projet arrêté. Le moteur Docker global reste démarré.'
