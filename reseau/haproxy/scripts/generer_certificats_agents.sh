#!/usr/bin/env bash
# Creates per-agent client certificates trusted by the active P5 test CA.
# The generated keys stay under reseau/haproxy/certs/agents/ (gitignored).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CERT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)/certs"
AGENT_DIR="$CERT_DIR/agents"
CA_CERT="$CERT_DIR/ca.crt"
CA_KEY="$CERT_DIR/ca.key"

if [[ ! -f "$CA_CERT" || ! -f "$CA_KEY" ]]; then
  echo "Missing P5 test CA; create it first with scripts/certs_dev.sh" >&2
  exit 1
fi

mkdir -p "$AGENT_DIR"
for name in vision_ch12 verif securite isolement comm supervision; do
  cert="$AGENT_DIR/$name.crt"
  key="$AGENT_DIR/$name.key"
  csr="$AGENT_DIR/$name.csr"
  if [[ -f "$cert" && -f "$key" ]]; then
    openssl verify -CAfile "$CA_CERT" "$cert" >/dev/null
    continue
  fi
  if [[ -e "$cert" || -e "$key" ]]; then
    echo "Incomplete certificate pair for $name; refusing to overwrite it" >&2
    exit 1
  fi
  openssl req -new -newkey rsa:2048 -nodes -keyout "$key" -out "$csr" \
    -subj "/CN=$name" 2>/dev/null
  openssl x509 -req -in "$csr" -CA "$CA_CERT" -CAkey "$CA_KEY" \
    -CAcreateserial -days 365 -out "$cert" 2>/dev/null
  rm -f "$csr"
  chmod 600 "$key"
  openssl verify -CAfile "$CA_CERT" "$cert"
done

echo "P5 client certificates are ready in $AGENT_DIR"
