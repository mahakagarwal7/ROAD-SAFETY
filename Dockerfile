FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY roadsentry roadsentry
COPY scripts scripts
ENV ROADSENTRY_DATA=/data YOLO_CONFIG_DIR=/data
VOLUME /data
EXPOSE 8000
CMD ["python", "-m", "roadsentry.app", "--host", "0.0.0.0"]
