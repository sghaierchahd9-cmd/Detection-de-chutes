FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
      libglib2.0-0 libgl1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY vision/requirements-agent.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
# Les features partagées chargent ces deux dépendances à l'import.
RUN pip install --no-cache-dir pandas==2.3.3 PyYAML==6.0.3
COPY Agent_skeleton/base_agent.py /app/Agent_skeleton/base_agent.py
COPY vision/vision_agent.py vision/features.py vision/lstm_model.py \
     vision/data_utils.py vision/sqlite_queue.py vision/event_features.py /app/vision/
COPY vision/models /app/vision/models
COPY vision/config.yaml /app/vision/config.yaml
ENV PYTHONPATH=/app/Agent_skeleton
WORKDIR /app/vision

CMD ["python", "-u", "vision_agent.py"]
