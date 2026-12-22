FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY simulator.py .
ARG COMMIT=""
ENV NIBE_COMMIT=$COMMIT NIBE_CONFIG=/config/config.toml NIBE_DB=/data/nibe.db TZ=Europe/Stockholm
EXPOSE 8080
# Frisk = appen svarar. Att pumpen är borta är ett larm, inte ett fel på appen.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --start-interval=2s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/version', timeout=4)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
