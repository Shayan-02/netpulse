FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NETPULSE_AUTH_ENABLED=true \
    NETPULSE_ALLOWED_CIDRS=127.0.0.0/8

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN apt-get update && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --upgrade "pip>=26.2" "setuptools>=84.1.0" \
    && python -m pip install --no-cache-dir ".[snmp]" \
    && useradd --create-home --uid 10001 netpulse \
    && mkdir -p /data \
    && chown -R netpulse:netpulse /app /data

USER netpulse
EXPOSE 8080
CMD ["uvicorn", "netpulse.main:app", "--host", "0.0.0.0", "--port", "8080"]
