FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir "mcp>=2.3,<3" httpx feedparser uvicorn "google-cloud-firestore>=2.16"
COPY config ./config
COPY services ./services
ENV PORT=8080 CACHE_BACKEND=firestore
CMD ["python", "-m", "services.sources_mcp.server"]
