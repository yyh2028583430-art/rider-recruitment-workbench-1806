"""Task 1 agent session mock and Task 5 vault mock contract tests."""
from conftest import make_employee
from app.security import issue_token


async def _token():
    emp_id = await make_employee()
    return issue_token(
        {
            "id": emp_id,
            "username": "zhang.wei",
            "name": "张伟",
            "employee_no": "E1001",
            "role": "recruiter",
        }
    )


async def _session(client):
    created = await client.post("/api/v1/agent/sessions", json={})
    assert created.status_code == 201
    return created.json()["session_id"]


async def test_agent_fills_fields_sequentially(client):
    sid = await _session(client)
    headers = {"X-Session-Token": sid}
    first = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers=headers,
        json={"text": "我叫样本甲"},
    )
    assert first.status_code == 200
    assert first.json()["progress"]["done"] == 1
    assert first.json()["progress"]["fields"] == ["name"]
    second = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers=headers,
        json={"text": "19900000001"},
    )
    assert second.json()["progress"]["done"] == 2
    assert second.json()["progress"]["fields"] == ["name", "phone"]


async def test_agent_minor_action(client):
    sid = await _session(client)
    response = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers={"X-Session-Token": sid},
        json={"text": "我未满18岁，是未成年"},
    )
    assert response.json()["actions"] == ["end_minor"]


async def test_agent_handoff_action(client):
    sid = await _session(client)
    response = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers={"X-Session-Token": sid},
        json={"text": "我要投诉，请转人工"},
    )
    assert response.json()["actions"] == ["handoff"]


async def test_agent_show_stations_action(client):
    sid = await _session(client)
    response = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers={"X-Session-Token": sid},
        json={"text": "最近有哪些站点"},
    )
    assert response.json()["actions"] == ["show_stations"]
    assert len(response.json()["quick_replies"]) == 3


async def test_agent_session_token_enforced(client):
    sid = await _session(client)
    missing = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages", json={"text": "你好"}
    )
    assert missing.status_code == 401
    assert missing.json()["code"] == "INVALID_TOKEN"
    wrong = await client.post(
        f"/api/v1/agent/sessions/{sid}/messages",
        headers={"X-Session-Token": "wrong"},
        json={"text": "你好"},
    )
    assert wrong.status_code == 401


async def test_vault_tokenize_deterministic_and_mask(client):
    token = "Bearer " + await _token()
    first = await client.post(
        "/api/v1/vault/tokenize",
        headers={"Authorization": token},
        json={"type": "phone", "value": "199-0000-0001"},
    )
    assert first.status_code == 200
    value = first.json()["token"]
    assert value.startswith("vt_phone_")
    second = await client.post(
        "/api/v1/vault/tokenize",
        headers={"Authorization": token},
        json={"type": "phone", "value": "19900000001"},
    )
    assert second.json()["token"] == value
    masked = await client.post(
        "/api/v1/vault/mask",
        headers={"Authorization": token},
        json={"token": value},
    )
    assert masked.json()["masked"] == "199****0001"


async def test_vault_detokenize_requires_reason_and_writes_audit(client):
    token = "Bearer " + await _token()
    created = await client.post(
        "/api/v1/vault/tokenize",
        headers={"Authorization": token},
        json={"type": "phone", "value": "19900000001"},
    )
    vt = created.json()["token"]
    no_reason = await client.post(
        "/api/v1/vault/detokenize",
        headers={"Authorization": token},
        json={"token": vt, "reason": "   "},
    )
    assert no_reason.status_code == 400
    assert no_reason.json()["code"] == "REASON_REQUIRED"
    ok = await client.post(
        "/api/v1/vault/detokenize",
        headers={"Authorization": token},
        json={"token": vt, "reason": "需电话确认面试时间"},
    )
    assert ok.status_code == 200
    assert ok.json()["value"] == "19900000001"
    assert ok.headers["cache-control"] == "no-store"
    audit = await client.get(
        "/api/v1/audit-logs?action=vault.detokenize", headers={"Authorization": token}
    )
    assert audit.json()["total"] == 1
    assert "19900000001" not in str(audit.json()["items"])
