# Tech News Factory

A weekly tech briefing for a technology VP/CTO, delivered Fridays at 7:30 AM Eastern.
Daily collection plus a Friday research-and-write run by Claude on Vertex AI, with
sources behind MCP servers, one API gateway, a fetch cache, and Cloud Storage.
Design: `docs/pipeline-architecture-v2.md` (project files).

## Layout

| Path | What |
| --- | --- |
| `services/sources_mcp/` | MCP server: `hn_top`, `rss_fetch`, `gov_feeds`, `fetch_article`, with a TTL cache |
| `config/feeds.json` | Tech press and government feeds |
| `tests/` | Unit tests and an end-to-end MCP-over-HTTP test |

Still to build: the collect/triage job, the writer, archive-mcp, delivery-mcp, gateway config, schedules.

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m services.sources_mcp.server   # MCP endpoint at http://localhost:8080/mcp
```

The server runs in stateless HTTP mode with plain JSON responses (no SSE), so it
works behind Google API Gateway or any plain HTTP proxy.

## Google Cloud setup (run once, signed in as yourself)

```bash
PROJECT=tech-news-factory-$RANDOM
gcloud projects create $PROJECT
gcloud billing accounts list                       # pick the billing account id
gcloud billing projects link $PROJECT --billing-account=BILLING_ID
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com cloudscheduler.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com storage.googleapis.com \
  aiplatform.googleapis.com apigateway.googleapis.com servicecontrol.googleapis.com \
  servicemanagement.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com billingbudgets.googleapis.com
gcloud billing budgets create --billing-account=BILLING_ID \
  --display-name="Tech News Factory" --budget-amount=20USD \
  --filter-projects=projects/$PROJECT \
  --threshold-rule=percent=0.75 --threshold-rule=percent=1.0   # alerts at $15 and $20
gcloud firestore databases create --location=us-central1
```

Claude models on Vertex AI must also be enabled once in Model Garden
(Claude Sonnet and Claude Haiku) for the project.

## Deploy sources-mcp

```bash
gcloud run deploy sources-mcp --source . --region us-central1 \
  --no-allow-unauthenticated --set-env-vars CACHE_BACKEND=firestore
gcloud firestore fields ttls update expires_at --collection-group=fetch_cache --enable-ttl
```
