# Slim Duck.ai image/chat API for small containers (512 MB target).
# Camoufox browser stripped: fonts are 2.1 GB of the 2.5 GB install —
# keep only a minimal set; single-process prefs in service.py keep RAM low.
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgtk-3-0 libdbus-glib-1-2 libxt6 libasound2 libx11-xcb1 libxcomposite1 \
    libxdamage1 libxext6 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 \
    libcairo2 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0 \
    libatspi2.0-0 fonts-dejavu-core ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV TMPDIR=/app/tmp HOME=/root
RUN mkdir -p /app/tmp && python -m camoufox fetch || true
# Strip the fat: most bundled fonts, test/addon payloads, ML runtimes.
RUN B=$(ls -d /root/.cache/camoufox/browsers/official/*/ | head -1) && \
    echo "browser dir: $B" && \
    rm -rf "$B/fonts/L" "$B/fonts/LM" "$B/fonts/LMW" "$B/fonts/LW" \
           "$B/fonts/MW" "$B/fonts/W" "$B/gfxtest" "$B/gmp-clearkey" \
           "$B/libonnxruntime.so" "$B/libmozinference.so" && \
    mkdir -p /root/.cache/camoucat && \
    rm -rf /root/.cache/camoucat/browsers && \
    ln -s /root/.cache/camoufox/browsers /root/.cache/camoucat/browsers && \
    cp /root/.cache/camoufox/config.json /root/.cache/camoucat/config.json && \
    touch /root/.cache/camoucat/.0.5_FLAG && \
    chmod -R a+rX /root/.cache /usr/local/lib/python3.12/site-packages/fpgen 2>/dev/null; du -sh /root/.cache/camoufox
COPY app/ ./app/
COPY perchance-test/ ./perchance-test/
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

# trigger redeploy
