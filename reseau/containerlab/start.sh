#!/bin/bash
set -e

echo "[1/4] Activation du module noyau VLAN (8021q)..."
sudo modprobe 8021q || true

echo "[2/4] Déploiement de la topologie réseau Containerlab..."
mkdir -p ./suricata-logs
sudo containerlab deploy -t lab.yml --reconfigure

echo "[3/4] Préparation de l'environnement Python d'isolement..."
if [ ! -d "./venv" ]; then
    python3 -m venv ./venv
    ./venv/bin/pip install -r requirements.txt
fi

echo "[4/4] Démarrage de l'agent d'isolement (MQTT + API port 8000)..."
sudo ./venv/bin/python ./isolation_agent.py
