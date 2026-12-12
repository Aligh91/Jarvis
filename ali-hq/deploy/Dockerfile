# Optional deployment tooling ONLY (the app itself is stdlib Python; no pip installs). NOT built/tested in the authoring environment.
FROM python:3.12-slim
RUN useradd -m alihq
WORKDIR /app
COPY hq/ hq/
COPY web/ web/
COPY agents/ agents/
COPY hooks/ hooks/
USER alihq
ENV ALIHQ_HOME=/data ALIHQ_ALLOWED_HOSTS=""
VOLUME /data
EXPOSE 8765
# Bind inside the container only; TLS terminates at the reverse proxy / tunnel in front. Requires `set-password` first (serve refuses otherwise).
CMD ["python", "-m", "hq", "serve", "--host", "0.0.0.0", "--port", "8765", "--behind-https-proxy"]
