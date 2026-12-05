# always-on-agent

An open-source **Always-on Agent Platform** — an agent that *feels* always on,
while actually sleeping almost all the time.

Built on the design in Anthropic's "Building always-on agents" (Nov 2026):

1. "Always-on" is a user-experience property, not a process property.
2. All work happens in short **runs**: event → work → persist state → exit.
3. Runs execute inside a **session**.
4. Five primitives, strictly separated: **Event Inbox · Timers · Memory · Permissions · Outbox**.

No event, no tokens burned.

## Quickstart (demo, no API key needed)

Requires Python 3.12+.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# End-to-end demo on SQLite with the deterministic mock LLM:
aoa demo

# API + embedded worker:
AOA_EMBED_WORKER=1 aoa serve          # http://localhost:8000/docs
curl -X POST localhost:8000/inbox/events -H 'content-type: application/json' \
  -d '{"source":"curl","source_id":"1","payload":{"text":"hello"}}'
curl localhost:8000/outbox
```

With a real model:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
pip install -e ".[anthropic]"
aoa serve        # terminal 1
aoa worker       # terminal 2
```

With a local LLM (Ollama / any OpenAI-compatible endpoint):

```bash
# Example: gpt-oss:120b on a LAN Ollama host (GMKtec EVO X2)
export AOA_LLM_PROVIDER=ollama
export AOA_OPENAI_BASE_URL=http://192.168.2.164:11434/v1
export AOA_OPENAI_MODEL=gpt-oss:120b
export AOA_LLM_TIMEOUT_SECONDS=600   # local 120B models need ~1 min to reload after idle
aoa serve
aoa worker
```

Verified 2026-12-05 against Ollama on EVO X2 (192.168.2.164:11434):
full end-to-end runs (plain reply + `remember` tool call + memory
persistence) passed with both `gpt-oss:120b` (plain 67.8s, remember
157.8s) and `glm-4.7-flash:latest` (plain 20.2s, remember 198.3s).
Note: the first request to an unloaded model can time out while the
GPU is busy serving another workload — expect ~1 min model load when
the EVO is idle, and longer under contention.

## Production (PostgreSQL)

```bash
cp .env.example .env   # set ANTHROPIC_API_KEY
docker compose up --build
# api :8000, worker, postgres — see docker-compose.yml
alembic upgrade head   # migrations (Phase 1 schema also auto-creates for demo)
```

## How it works

| Primitive | What it does |
|---|---|
| **Event Inbox** | Every event (HTTP, timer, webhook, CLI) is persisted first, deduplicated on `(source, source_id)`, then claimed atomically by exactly one worker. Status: `pending → processing → done/failed`. |
| **Timers** | `follow_up` (one-shot) and `schedule` (cron / interval) live in their own table. When due, a timer only *enqueues an Inbox event* — it never runs the agent directly. |
| **Memory** | Instructions, memos and task progress in the DB — they survive worker death and are loaded at the start of every run. |
| **Permissions** | Every tool call passes a gate: `allow_all` / `deny_all` / `manual`. In `manual`, non-safe tools create an approval request and the run pauses as `waiting_approval`. Switch at runtime via `PUT /permissions/mode`. |
| **Outbox** | The agent's only channel to the user. Persist-first, then delivered (console by default, webhook via `AOA_OUTBOX_WEBHOOK_URL`). |

The **Agent Loop** (`src/always_on_agent/core/agent_loop.py`) wires it together:
claim event → load memory → LLM + tools (`current_time`, `remember`,
`set_followup_timer`) → reply via Outbox → mark done → sleep.

## API (prefix `/api/v1`, also mounted at root)

- `POST /inbox/events` · `GET /inbox/events` · `POST /inbox/process-one`
- `POST /timers` · `GET /timers` · `DELETE /timers/{id}` · `POST /timers/fire-due`
- `GET/POST /memory` · `DELETE /memory/{key}`
- `POST /outbox/send` · `GET /outbox`
- `GET/PUT /permissions/mode` · `GET /permissions/requests` · `POST /permissions/requests/{id}/approve|deny`
- `GET /sessions` · `GET /runs` · `GET /health`

Interactive docs at `/docs` when the server is running.

## Layout

```
src/always_on_agent/
  config.py          # Pydantic Settings + YAML
  models.py          # tables for the 5 primitives + Session/Run
  db.py
  schemas.py
  main.py            # FastAPI app (optional embedded worker)
  cli.py             # aoa serve|worker|scheduler|send|demo
  api/routes.py
  core/
    inbox.py  timers.py  memory.py  permissions.py  outbox.py
    agent_loop.py  worker.py  tools.py
    compaction.py  dreaming.py  credential_proxy.py   # Phase 2 stubs, interfaces fixed
  llm/
    base.py  claude.py  mock.py     # model-agnostic boundary
alembic/             # migrations
tests/               # inbox dedup/claim, timers, memory, permissions, agent loop, API
docs/ARCHITECTURE.md # full design + Phase 2 plan
docker-compose.yml   # api + worker + postgres
```

## Phase 2 (designed, interfaces in place)

Deferred tool-call resume, Credential Proxy, classifier-based Auto mode,
session compaction, Dreaming (memory consolidation), and message throttling.
See `docs/ARCHITECTURE.md`.

## Tests

```bash
pytest -q
```

## License

MIT
