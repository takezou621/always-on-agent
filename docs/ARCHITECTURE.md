# Architecture

Design follows Anthropic, "Building always-on agents" (Nov 2026):
"always-on" is a user-experience property, not a process property.
The agent sleeps almost all the time; an event wakes a short **run**,
the run does its work, persists state, and exits.

```
            ┌─────────────┐   fire    ┌──────────────┐
  HTTP / CLI│  Timers     │──────────▶│              │
 ──────────▶│ (follow_up /│           │  Event Inbox │◀── external webhooks
            │  schedule)  │           │  (persisted) │
            └─────────────┘           └──────┬───────┘
                                             │ claim (1 worker / inbox)
                                             ▼
   ┌──────────┐  load   ┌──────────────────────────────┐  send  ┌──────────┐
   │  Memory  │────────▶│  Run (inside a Session)      │───────▶│  Outbox  │
   │(persisted)│◀───────│  LLM ⇄ tools                 │        │(persisted)│
   └──────────┘  write  │    ▲                         │        └──────────┘
                        │    │ Permission gate         │
                        └────┼─────────────────────────┘
                             │ allow / deny / manual approval
                        ┌────┴───────────┐
                        │  Permissions   │
                        └────────────────┘
```

## The 5 primitives (kept strictly separate)

| Primitive | Module | Table | Responsibility |
|---|---|---|---|
| Event Inbox | `core/inbox.py` | `events` | Durable event queue, dedup `(source, source_id)`, atomic claim, status pending/processing/done/failed |
| Timers | `core/timers.py` | `timers` | One-shot follow-ups + recurring schedules; firing only enqueues an Inbox event |
| Memory | `core/memory.py` | `memory_entries` | Instructions / memos / progress that survive worker death; loaded at run start |
| Permissions | `core/permissions.py` | `permission_requests`, `app_settings` | allow_all / deny_all / manual gate in front of every tool call |
| Outbox | `core/outbox.py` | `outbox_messages` | Persist-first user messaging; pluggable sender (console/webhook) |

## Session & Run

- **Session** = long-lived context container per inbox (one active session per inbox in Phase 1).
- **Run** = one short execution: exactly one event, bounded tool loop (max 5 LLM turns), then exit.
  Run states: `running / completed / failed / waiting_approval`.

## Concurrency

- DB claim is atomic (row update in a transaction; `FOR UPDATE SKIP LOCKED` on PostgreSQL).
- An in-process per-inbox lock guarantees no two runs for the same inbox overlap in one worker process.
  Multi-process deployments rely on the DB claim + a future per-inbox advisory lock (Phase 2).

## Phase 2 design (interfaces already in place)

- **Deferred tool call**: manual permission mode already ends a run as
  `waiting_approval` with a durable `PermissionRequest`; Phase 2 adds automatic
  resume of the exact tool call after approval.
- **Credential Proxy** (`core/credential_proxy.py`): credentials live outside the
  agent process; tools request scoped, short-lived credentials at call time.
- **Auto mode**: a classifier in the Permission gate between manual and allow_all —
  safe calls pass, dangerous calls escalate to manual approval.
- **Compaction** (`core/compaction.py`): summarise old runs into `Session.context`
  when a token budget is exceeded.
- **Dreaming** (`core/dreaming.py`): a scheduled timer wakes consolidation runs that
  deduplicate/promote memory entries.
- **Message throttling**: `AOA_MIN_OUTBOX_INTERVAL_SECONDS` + quiet-by-default policy
  in the Outbox sender; start quiet, increase only on user signal.

## LLM boundary

`llm/base.py` defines `BaseLLM.complete(system, messages, tools)`.
Providers: `ClaudeLLM` (Anthropic API), `OpenAICompatibleLLM`
(`llm/openai_compatible.py` — Ollama / LM Studio / vLLM / OpenAI;
select with `AOA_LLM_PROVIDER=ollama`, `AOA_OPENAI_BASE_URL`,
`AOA_OPENAI_MODEL`) and `MockLLM` (deterministic, no key — used for
demo/tests). Adding a provider = one new class, no Agent Loop changes.
Tool-call history is normalised in the Agent Loop as
`assistant_tool_call` messages and translated by each provider into its
native shape (Anthropic tool_use blocks / OpenAI tool_calls).
