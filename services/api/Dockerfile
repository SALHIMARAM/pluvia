FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY services/api/requirements.txt /tmp/api-requirements.txt
COPY services/ingestion/requirements.txt /tmp/ingestion-requirements.txt
RUN pip install --no-cache-dir \
    -r /tmp/api-requirements.txt \
    -r /tmp/ingestion-requirements.txt

COPY services/api /app/services/api
COPY services/ingestion /app/services/ingestion
COPY services/forecast /app/services/forecast

WORKDIR /app/services/api

EXPOSE 8000 8001

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
