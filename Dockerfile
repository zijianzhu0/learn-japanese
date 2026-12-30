FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium \
        ffmpeg \
        fonts-noto-cjk \
        nodejs \
        npm \
    && rm -rf /var/lib/apt/lists/*

RUN npm install --global @openai/codex

WORKDIR /app

RUN pip install --no-cache-dir 'PyJWT[crypto]>=2.10.1,<3' \
    && useradd --create-home --uid 1000 reader \
    && mkdir -p /content/articles /content/state /content/videos \
    && chown -R reader:reader /content

COPY server/ server/
COPY scripts/ scripts/
COPY templates/ templates/
COPY data/ data/
COPY assets/ assets/
COPY *.html favicon.svg ./

USER reader

ENV HOST=0.0.0.0
ENV PORT=8765

EXPOSE 8765

CMD ["python", "-m", "server.local_tts_server"]
