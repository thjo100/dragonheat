FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY simulator.py .
ENV NIBE_CONFIG=/config/config.toml NIBE_DB=/data/nibe.db TZ=Europe/Stockholm
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
