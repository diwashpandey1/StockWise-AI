FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY Backend/requirements.txt /app/Backend/requirements.txt
RUN pip install --no-cache-dir -r /app/Backend/requirements.txt

COPY Backend /app/Backend
COPY ml /app/ml
COPY Data/processed/*.csv Data/processed/*.json /app/Data/processed/
COPY Data/processed/partial_training/*.csv Data/processed/partial_training/*.json /app/Data/processed/partial_training/

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/app/Backend
ENV PORT=8000
EXPOSE 8000
WORKDIR /app/Backend
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
