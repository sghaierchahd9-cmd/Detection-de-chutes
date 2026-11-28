FROM python:3.11-slim

WORKDIR /app
COPY machine-learning/requirements-agent.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY Agent_skeleton/base_agent.py /app/skeleton/base_agent.py
COPY machine-learning/agent_verif.py machine-learning/filtre.joblib /app/
ENV AGENT_SKELETON_DIR=/app/skeleton

CMD ["python", "-u", "agent_verif.py"]
