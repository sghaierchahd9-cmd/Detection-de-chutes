FROM python:3.11-slim

WORKDIR /app
COPY comm/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY Agent_skeleton/base_agent.py /app/base_agent.py
COPY comm/__init__.py /app/comm/__init__.py
COPY comm/agent.py /app/comm/agent.py
COPY comm/telegram_bot.py /app/comm/telegram_bot.py

CMD ["python", "-m", "comm.agent"]
