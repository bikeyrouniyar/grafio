FROM python:3.12-slim

RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml .
COPY src/ src/

RUN pip install --no-cache-dir -e .

RUN mkdir -p /data /repos
ENV GRAFIO_SERVER__DB_PATH=/data/grafio.db

EXPOSE 9742

HEALTHCHECK --interval=30s --timeout=5s \
  CMD curl -f http://localhost:9742/health || exit 1

CMD ["grafio", "serve", "--host", "0.0.0.0", "--port", "9742"]
