# Agent Isolement (P4). Construit depuis la RACINE du dépôt (voir docker-compose.yml)
FROM python:3.12-slim
WORKDIR /app
COPY isolement/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
# Squelette commun fourni par P6
COPY Agent_skeleton/base_agent.py /app/skeleton/base_agent.py
COPY isolement/isolement_agent.py isolement/executeurs.py isolement/inventaire.json /app/
ENV SKELETON_DIR=/app/skeleton \
    INVENTAIRE=/app/inventaire.json \
    ETAT_PATH=/data/etat_isolement.json
EXPOSE 8090
CMD ["python", "-u", "isolement_agent.py"]
