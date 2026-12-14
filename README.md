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
| `pipeline/collect.py` | Daily job: calls sources-mcp, writes `raw/{date}/`, drops URLs seen in the last 60 days, triages with Claude Haiku on Vertex AI |
| `pipeline/triage.py` | Triage prompt and structured output (section, player, score, one-line summary) |
| `pipeline/storage.py`, `pipeline/seen.py` | Local folder or Cloud Storage; local JSON or Firestore dedup |
| `tests/` | Unit tests and an end-to-end MCP-over-HTTP test |

Still to build: the writer, archive-mcp, delivery-mcp, gateway config, schedules.

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m services.sources_mcp.server   # MCP endpoint at http://localhost:8080/mcp

# Collect job (needs Google Cloud sign-in for the Claude calls)
gcloud auth application-default login
GCP_PROJECT=your-project python -m pipeline.collect   # writes .data/raw/{date}/
```

The server runs in stateless HTTP mode with plain JSON responses (no SSE), so it
works behind Google API Gateway or any plain HTTP proxy.

## Google Cloud setup (run once)

Open [Cloud Shell](https://shell.cloud.google.com) signed in as yourself, then:

```bash
git clone https://github.com/julsome/tech-news-factory && cd tech-news-factory
bash scripts/setup_gcp.sh
```

It creates the project, links billing, sets a $20 budget with alerts at $15 and $20,
enables the APIs, and creates Firestore, the `raw` and `issues` buckets and the
`pipeline` service account. Afterwards, enable Claude Sonnet and Claude Haiku
in Vertex AI Model Garden.

**This repo is public:** never commit keys or tokens. They go in Secret Manager.

## Deploy sources-mcp

```bash
gcloud run deploy sources-mcp --source . --region us-central1 \
  --no-allow-unauthenticated --set-env-vars CACHE_BACKEND=firestore
```
