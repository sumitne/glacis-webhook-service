# Glacis AI Webhook Ingestion Service

Production-oriented backend that ingests arbitrary vendor webhook JSON, acknowledges in under one second, classifies and normalizes events via an **LLM** (default: **Groq** free tier), and persists entity lifecycles in **PostgreSQL** with idempotency and out-of-order handling.

## Overview

Logistics and financial vendors send real-time webhooks in incompatible shapes. This service:

1. Accepts any JSON payload at `POST /webhooks`
2. Returns `202 Accepted` immediately after durable write
3. Processes asynchronously in a dedicated worker
4. Uses an LLM to classify (`SHIPMENT` | `INVOICE` | `UNCLASSIFIED`) and map vendor language to canonical states
5. Applies monotonic state-machine rules so duplicate and late events do not corrupt entity state

```mermaid
sequenceDiagram
    participant Vendor
    participant API as FastAPI_Ingest
    participant DB as PostgreSQL
    participant Worker
    participant LLM as Groq

    Vendor->>API: POST /webhooks
    API->>DB: INSERT raw_webhook
    API-->>Vendor: 202 + receipt_id
    Worker->>DB: claim pending FOR UPDATE SKIP LOCKED
    Worker->>LLM: classify + normalize
    Worker->>DB: entity_events + state update
```

## Quick start

### Prerequisites

- Docker and Docker Compose
- Free **Groq API key** from [console.groq.com](https://console.groq.com)

### Run (default — Groq)

```bash
cp .env.example .env
# Edit .env and set: GROQ_API_KEY=gsk_your_key_here

docker compose up --build
```

Services:

| Service | URL / role |
|---------|------------|
| API | http://localhost:8000 |
| Postgres | localhost:5432 |
| Worker | polls DB, calls Groq |

### Alternative LLM providers

| Provider | Cost | Setup |
|----------|------|--------|
| **groq** (default) | Free tier | `GROQ_API_KEY` in `.env` |
| **ollama** | Free, local | `LLM_PROVIDER=ollama` and `docker compose --profile ollama up` |
| **anthropic** | Paid | `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `pip install anthropic` |

### Ingest a webhook

```bash
curl -s -X POST http://localhost:8000/webhooks \
  -H "Content-Type: application/json" \
  -d @- <<'EOF'
{
  "carrier_scac": "MAEU",
  "event_msg_id": "MAEU-EVT-2026-04-22-0001",
  "transport_doc": { "type": "MBL", "number": "MAEU240498712" },
  "container": "MSKU7748112",
  "milestone": "Loaded onboard and sailed",
  "milestone_at": "2026-04-21T22:47:00+08:00"
}
EOF
```

Response:

```json
{ "receipt_id": "<uuid>", "status": "accepted" }
```

### Check status and entities

```bash
curl http://localhost:8000/webhooks/<receipt_id>
curl http://localhost:8000/shipments/shipment:MAEU240498712:MSKU7748112
curl http://localhost:8000/invoices/invoice:GFP-INV-2026-Q2-08821
```

### Seed all appendix payloads

```bash
pip install httpx
python scripts/seed_demo.py
```

## Canonical states

**Shipment lifecycle:** `PICKED_UP` → `IN_TRANSIT` → `OUT_FOR_DELIVERY` → `DELIVERED`

**Invoice lifecycle:** `ISSUED` → `PAID` (terminal alternatives: `VOIDED`, `REFUNDED`)

## API reference

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/webhooks` | Ingest arbitrary JSON; returns `202` |
| `GET` | `/health` | Liveness |
| `GET` | `/webhooks/{receipt_id}` | Processing status |
| `GET` | `/shipments/{entity_key}` | Shipment state + event history |
| `GET` | `/invoices/{entity_key}` | Invoice state + event history |

Optional headers: `X-Vendor-Id`, `X-Idempotency-Key`

## Architecture

### Layers

| Layer | Path | Responsibility |
|-------|------|----------------|
| API | `app/api/` | Fast ingest, no LLM on hot path |
| Worker | `app/worker/` | Poll, normalize, apply state |
| Normalization | `app/normalization/` | Pluggable LLM client + prompts |
| Domain | `app/domain/` | Pydantic schemas, state machine |
| Persistence | `app/persistence/` | SQLAlchemy models, repository |

### Architectural decisions

1. **Async acknowledgment** — Vendors get `202` after a single DB insert. LLM latency (seconds) never blocks ingest.
2. **Separate worker container** — Clear process boundary; scales independently in production.
3. **Single LLM call per webhook** — Classification + normalization in one structured JSON response (cost/latency vs. multi-step chains).
4. **PostgreSQL** — JSONB for raw payloads, transactional consistency, `FOR UPDATE SKIP LOCKED` for concurrent workers.
5. **Pydantic validation** — LLM output is parsed strictly; one automatic retry on validation failure.

### Idempotency (two layers)

1. **Ingest:** Identical payload hash already `processed`/`duplicate` → new row marked `duplicate`, still returns `202` (vendors must not see errors on replay).
2. **Worker:** Unique `(entity_key, idempotency_key)` from LLM-extracted vendor event id prevents double application.

### Out-of-order events

`app/domain/state_machine.py` ranks states and only advances when the new rank is higher (with exceptions for `REFUNDED` after `PAID`, `VOIDED` from `ISSUED`). Late low-rank events are stored in history with `applied=false` but do not downgrade current state. Terminal states block regression.

## Trade-offs (time-boxed)

| Choice | Rationale | Production alternative |
|--------|-----------|------------------------|
| DB polling worker | Simple, no extra infra | SQS / Kafka consumer |
| LLM for all vendors | Handles undocumented schemas | Per-vendor rules + LLM fallback |
| Payload hash dedup | Catches exact replays | Semantic dedup / vendor signing |
| No auth on ingest | Faster demo | HMAC per vendor, API keys |
| Groq llama-3.1-8b-instant default | Free tier, reliable JSON | Claude for highest accuracy |

## Resiliency

- Sub-second ingest path (no external calls)
- `FOR UPDATE SKIP LOCKED` for safe horizontal scaling of workers
- Per-webhook transactions with nested savepoints on event insert
- Retry up to 3 times on transient failures (`WORKER_MAX_RETRIES`)
- Duplicate webhooks marked without mutating entity state

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `groq` | `groq`, `ollama`, or `anthropic` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama API URL |
| `OLLAMA_MODEL` | `llama3.2` | Model name to pull/use |
| `GROQ_API_KEY` | — | **Required** for default Groq setup |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | Groq model id |
| `ANTHROPIC_API_KEY` | — | Required when `LLM_PROVIDER=anthropic` |
| `ANTHROPIC_MODEL` | `claude-3-5-haiku-20241022` | Claude model id |
| `DATABASE_URL` | `postgresql+asyncpg://...` | Async SQLAlchemy URL |
| `WORKER_POLL_INTERVAL_MS` | `500` | Worker idle poll |
| `WORKER_MAX_RETRIES` | `3` | Max retries before `failed` |

## Development

```bash
# Unit tests (no LLM, no DB)
pip install -e ".[dev]"
pytest tests/ -v

# Makefile shortcuts
make up
make logs
make seed
```

## Production roadmap

- **Queue:** SQS/Kafka between ingest and worker; dead-letter queues for poison payloads
- **Cache:** Redis for idempotency hot path and rate limiting
- **Observability:** OpenTelemetry traces (ingest → LLM → DB), metrics on classification distribution
- **Human review:** Low-confidence LLM scores routed to ops queue
- **Vendor contracts:** Golden-file tests per vendor; prompt caching per `carrier_scac` / `source`
- **Security:** Webhook HMAC verification, secrets manager, network policies
- **Stuck recovery:** Reaper for `processing` rows older than N minutes
- **Multi-region:** Read replicas, idempotent cross-region ingest

## License

Assessment submission — MIT or as required by Glacis hiring process.
