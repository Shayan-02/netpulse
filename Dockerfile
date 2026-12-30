FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 netpulse \
    && mkdir -p /data \
    && chown -R netpulse:netpulse /app /data

USER netpulse
EXPOSE 8080
CMD ["uvicorn", "netpulse.main:app", "--host", "0.0.0.0", "--port", "8080"]
