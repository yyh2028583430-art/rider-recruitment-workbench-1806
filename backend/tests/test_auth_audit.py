"""Employee JWT auth, audit log safety."""
from conftest import make_employee
from app.security import issue_token


async def test_login_success(client):
    await make_employee()
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": "zhang.wei", "password": "Demo@1806"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["employee"]["employee_no"] == "E1001"
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 28800


async def test_login_wrong_password(client):
    await make_employee()
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": "zhang.wei", "password": "wrong"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


async def test_me_with_bearer(client, auth_headers):
    response = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["name"] == "张伟"
    assert response.json()["employee_no"] == "E1001"


async def test_missing_and_invalid_token(client):
    assert (await client.get("/api/v1/candidates")).status_code == 401
    invalid = await client.get(
        "/api/v1/candidates", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "INVALID_TOKEN"


async def test_audit_logs_never_contain_plaintext(client, auth_headers):
    token = auth_headers["Authorization"]
    await client.post(
        "/api/v1/vault/tokenize",
        headers={"Authorization": token},
        json={"type": "phone", "value": "19900000001"},
    )
    logs = (await client.get("/api/v1/audit-logs", headers=auth_headers)).json()
    assert logs["total"] == 1
    assert "19900000001" not in str(logs["items"])
