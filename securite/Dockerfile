FROM python:3.12-slim

WORKDIR /app
COPY securite/requirements-agent.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY Agent_skeleton/base_agent.py /app/skeleton/base_agent.py
COPY securite/agent_securite.py /app/agent_securite.py

ENV SKELETON_DIR=/app/skeleton \
    INVENTAIRE_ISOLEMENT=/app/inventaire.json

CMD ["python", "-u", "agent_securite.py"]
