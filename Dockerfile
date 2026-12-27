FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AH_HOST=0.0.0.0 AH_PORT=8321 AH_DATA=/data
WORKDIR /app
COPY ahflips ahflips
COPY web web
RUN useradd --uid 10001 --no-create-home flips && mkdir /data && chown flips /data
USER flips
VOLUME /data
EXPOSE 8321
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8321/healthz', timeout=4)"]
CMD ["python", "-m", "ahflips"]
