#!/usr/bin/env bash
set -Eeuo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG_DIR="$REPO_DIR/config"
CLAB_DIR="$REPO_DIR/reseau/containerlab"
PROJECT_ENV="$CONFIG_DIR/project.env"

fail() { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
need_file() {
  [[ -s "$1" ]] || fail "Fichier requis absent ou vide : ${1#"$REPO_DIR"/}. Consulte README.md, section Configuration locale."
}

if [[ "$(id -u)" -ne 0 ]]; then
  exec sudo -E bash "$0" "$@"
fi

if ! docker info >/dev/null 2>&1; then
  echo 'Démarrage du moteur Docker natif Ubuntu/WSL…'
  service docker start || fail 'Impossible de démarrer Docker. Lance Ubuntu/WSL et vérifie Docker Engine natif.'
  for _ in {1..30}; do docker info >/dev/null 2>&1 && break; sleep 1; done
fi
docker info >/dev/null 2>&1 || fail 'Le moteur Docker ne répond pas.'
DOCKER_OS="$(docker info --format '{{.OperatingSystem}}' 2>/dev/null || true)"
[[ "$DOCKER_OS" != *'Docker Desktop'* ]] || fail 'Docker Desktop est actif pour cette distribution. Désactive son intégration WSL pour Ubuntu et utilise Docker Engine natif.'
command -v containerlab >/dev/null || fail 'Containerlab est absent d’Ubuntu. Installe-le en suivant reseau/README.md.'

if [[ ! -f "$PROJECT_ENV" ]]; then
  cp "$CONFIG_DIR/project.env.example" "$PROJECT_ENV"
  echo 'Création de config/project.env avec le mode caméra par défaut.'
fi
# This is a local, gitignored configuration file maintained by the project owner.
# shellcheck disable=SC1090
set -a
source "$PROJECT_ENV"
set +a

for required in config/common.env config/securite.env config/isolement.env supervision/.env; do
  need_file "$REPO_DIR/$required"
done
# Telegram is optional; the rest of P6 works without it.
[[ -f "$CONFIG_DIR/telegram.env" ]] || cp "$CONFIG_DIR/telegram.env.example" "$CONFIG_DIR/telegram.env"

VISION_MODE="${VISION_MODE:-camera}"
VISION_REPEAT_COUNT="${VISION_VIDEO_REPEAT_COUNT:-6}"
COMPOSE_FILES=(-f docker-compose.agents.yml)
case "$VISION_MODE" in
  camera)
    CAMERA_DEVICE="${VISION_CAMERA_DEVICE:-/dev/video0}"
    [[ -e "$CAMERA_DEVICE" ]] || fail "Caméra indisponible dans Ubuntu : $CAMERA_DEVICE. Active la caméra dans WSL ou choisis VISION_MODE=video dans config/project.env."
    COMPOSE_FILES+=(-f docker-compose.agents-camera.yml)
    ;;
  video)
    VIDEO_PATH="${VISION_VIDEO_PATH:-}"
    [[ -n "$VIDEO_PATH" && -r "$VIDEO_PATH" ]] || fail 'Avec VISION_MODE=video, renseigne VISION_VIDEO_PATH dans config/project.env avec un chemin visible depuis Ubuntu/WSL.'
    COMPOSE_FILES+=(-f docker-compose.agents-video.yml)
    export VISION_VIDEO_PATH="$VIDEO_PATH"
    export VISION_VIDEO_REPEAT_COUNT="$VISION_REPEAT_COUNT"
    ;;
  *) fail 'VISION_MODE doit valoir camera ou video dans config/project.env.' ;;
esac

echo 'Étape 1/4 — Déploiement du réseau Containerlab…'
bash "$CLAB_DIR/deploy.sh"

echo 'Étape 2/4 — Certificats clients P5…'
bash "$REPO_DIR/reseau/haproxy/scripts/generer_certificats_agents.sh"

echo 'Étape 3/4 — Vérification Compose…'
cd "$CLAB_DIR"
docker compose --profile vision -p gl3-p5-agents "${COMPOSE_FILES[@]}" config --quiet

echo 'Étape 4/4 — Construction et démarrage des agents P1–P7…'
docker compose --profile vision -p gl3-p5-agents "${COMPOSE_FILES[@]}" up --build -d

echo 'Attente des services…'
EXPECTED=(gl3-agent-verif gl3-agent-securite gl3-agent-isolement gl3-agent-comm gl3-agent-supervision gl3-prometheus-p5 gl3-grafana-p5)
[[ "$VISION_MODE" == camera ]] && EXPECTED+=(gl3-agent-vision)
all_running() {
  local container
  for container in "${EXPECTED[@]}"; do
    docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null | grep -q true || return 1
  done
}
for _ in {1..60}; do
  all_running && break
  sleep 2
done
for container in "${EXPECTED[@]}"; do
  state="$(docker inspect -f '{{if .State.Running}}en cours{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo absent)"
  printf '  %-28s %s\n' "$container" "$state"
done
all_running || fail 'Un ou plusieurs services ne tournent pas. Consulte leurs logs avec : docker logs --tail 80 NOM_DU_CONTENEUR'
if ! curl -fsS --max-time 5 http://127.0.0.1:18080/healthz >/dev/null; then
  fail 'Le tableau web P6 ne répond pas sur localhost:18080. Consulte docker logs --tail 80 gl3-agent-comm et les logs du proxy P5.'
fi

cat <<'EOF'

Projet démarré.
Tableau des alertes : http://localhost:18080
Vue caméra et squelette P1 : http://localhost:18080/vision
Grafana : http://localhost:13000
Prometheus : http://localhost:19090
Telegram : ouvre le bot et envoie /start pour autoriser la conversation.
EOF
