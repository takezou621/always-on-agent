#!/usr/bin/env bash
# Demo against a running API (AOA_EMBED_WORKER=1 aoa serve, or docker compose up)
set -e
BASE=${BASE:-http://localhost:8000}
echo "== enqueue event =="
curl -s -X POST "$BASE/inbox/events" -H 'content-type: application/json' \
  -d '{"source":"curl","source_id":"demo-1","payload":{"text":"hello from curl"}}' | head -c 400; echo
echo "== set a 10-second follow-up timer =="
curl -s -X POST "$BASE/timers" -H 'content-type: application/json' \
  -d '{"kind":"follow_up","delay_seconds":10,"event_payload":{"text":"follow-up fired"}}' | head -c 400; echo
echo "== outbox (wait a few seconds if worker is embedded) =="
curl -s "$BASE/outbox" | head -c 800; echo
