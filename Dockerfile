# KAT Market Discord bot — one always-on process.
# All background workers run inside this process (tasks.loop in
# cogs). Run exactly ONE instance. The optional WhatsApp webhook
# is a separate process: see compose.yaml profile "whatsapp".
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .
COPY kat_market ./kat_market
COPY migrations ./migrations

RUN useradd --create-home --uid 10001 kat
USER kat

# No HTTP healthcheck: the bot has no HTTP port (Discord Gateway
# only). Do not fake one. Liveness = process running + logs show
# "[KAT] Bot ready." The WhatsApp webhook service has /healthz.
# Process check example:
# HEALTHCHECK CMD python -c "import os; os.kill(1, 0)" || exit 1

CMD ["python", "bot.py"]
