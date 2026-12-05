from fastapi.testclient import TestClient

from always_on_agent.main import app

client = TestClient(app)


def test_health_and_event_flow():
    assert client.get("/health").json()["status"] == "ok"
    r = client.post("/inbox/events", json={"source": "http", "source_id": "api-1", "payload": {"text": "via api"}})
    assert r.status_code == 201
    event_id = r.json()["id"]
    # duplicate delivery is idempotent — same id returned
    r2 = client.post("/inbox/events", json={"source": "http", "source_id": "api-1", "payload": {"text": "dup"}})
    assert r2.json()["id"] == event_id
    assert client.post("/inbox/process-one").json()["processed"] is True
    assert client.get(f"/inbox/events/{event_id}").json()["status"] == "done"
    outbox = client.get("/outbox").json()
    assert any("via api" in m["content"] for m in outbox)


def test_timer_and_memory_api():
    r = client.post("/timers", json={"kind": "follow_up", "delay_seconds": 3600, "event_payload": {"text": "later"}})
    assert r.status_code == 201
    assert client.delete(f"/timers/{r.json()['id']}").json()["status"] == "cancelled"
    assert client.post("/memory", json={"key": "api-key-test", "value": "v1"}).status_code == 201
    assert any(e["key"] == "api-key-test" for e in client.get("/memory").json())
