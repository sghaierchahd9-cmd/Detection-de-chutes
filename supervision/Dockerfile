FROM python:3.11-slim

WORKDIR /app
COPY supervision/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY Agent_skeleton/base_agent.py /app/base_agent.py
COPY supervision/__init__.py /app/supervision/__init__.py
COPY supervision/agent.py /app/supervision/agent.py

CMD ["python", "-m", "supervision.agent"]
