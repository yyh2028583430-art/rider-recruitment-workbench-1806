"""AC1 / AC8: 100 leads import, dedup by phone token, three assignment rules."""
import csv
import io

from conftest import make_station


def phone(n):
    return "199%08d" % n


def sample_rows():
    rows = []
    for i in range(1, 51):
        rows.append({"name": f"样本{i:02d}", "phone": phone(i), "area_text": "测试区/并发路", "intended_station": "并发测试站", "source_channel": "seed-loadtest"})
    for i in range(1, 9):
        rows.append({"name": f"样本{i:02d}", "phone": f"+86 199-0000-{i:04d}", "area_text": "测试区/并发路", "intended_station": "并发测试站", "source_channel": "seed-loadtest"})
    for i in range(51, 63):
        rows.append({"name": f"样本{i:02d}", "phone": phone(i), "area_text": "滨江区/星河街道", "intended_station": "星海站", "source_channel": "channel_a"})
    for i in range(63, 78):
        rows.append({"name": f"样本{i:02d}", "phone": phone(i), "area_text": "高新区/云栖路", "intended_station": "", "source_channel": "channel_b"})
    for i in range(78, 93):
        rows.append({"name": f"样本{i:02d}", "phone": phone(i), "area_text": "其他区/待分配", "intended_station": "", "source_channel": "channel_c"})
    return rows


async def _stations():
    await make_station("并发测试站", quota=50, area_text="测试区/并发路")
    await make_station("星海站", quota=12, area_text="滨江区/星河街道")
    await make_station("云栖站", quota=8, area_text="高新区/云栖路")


async def test_import_100_counts(client, auth_headers):
    await _stations()
    response = await client.post(
        "/api/v1/leads",
        headers=auth_headers,
        json={"source_channel": "api", "leads": sample_rows()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["received"] == 100
    assert body["imported"] == 92
    assert body["duplicates"] == 8
    assert body["invalid"] == 0
    assert len(body["created_candidate_ids"]) == 92


async def test_assignment_rules(client, auth_headers):
    await _stations()
    body = (
        await client.post(
            "/api/v1/leads",
            headers=auth_headers,
            json={"source_channel": "api", "leads": sample_rows()},
        )
    ).json()
    assert body["assigned_by_rule"] == {
        "station": 62,
        "region": 15,
        "round_robin": 15,
        "unassigned": 0,
    }


async def test_dedup_second_import_all_duplicates(client, auth_headers):
    await _stations()
    await client.post(
        "/api/v1/leads",
        headers=auth_headers,
        json={"source_channel": "api", "leads": sample_rows()},
    )
    second = (
        await client.post(
            "/api/v1/leads",
            headers=auth_headers,
            json={"source_channel": "api", "leads": sample_rows()},
        )
    ).json()
    assert second["imported"] == 0
    assert second["duplicates"] == 100


async def test_invalid_rows_skipped(client, auth_headers):
    await _stations()
    rows = [
        {"name": "样本A", "phone": "19900000100"},
        {"name": "", "phone": "19900000101"},
        {"name": "样本B", "phone": "12345"},
        {"name": "样本C", "phone": "19900000102"},
    ]
    body = (
        await client.post(
            "/api/v1/leads", headers=auth_headers, json={"leads": rows}
        )
    ).json()
    assert body["received"] == 4
    assert body["imported"] == 2
    assert body["invalid"] == 2


async def test_leads_list_has_only_masked_tokens(client, auth_headers):
    await _stations()
    await client.post(
        "/api/v1/leads", headers=auth_headers, json={"leads": sample_rows()[:3]}
    )
    data = (await client.get("/api/v1/leads", headers=auth_headers)).json()
    assert data["total"] == 3
    for item in data["items"]:
        assert "phone" not in item and "name" not in item
        assert item["phone_token"].startswith("vt_phone_")


async def test_csv_file_import(client, auth_headers):
    await _stations()
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=["name", "phone", "area_text", "intended_station", "source_channel"]
    )
    writer.writeheader()
    for row in sample_rows()[:5]:
        writer.writerow(row)
    response = await client.post(
        "/api/v1/leads/import",
        headers=auth_headers,
        files={"file": ("leads.csv", buffer.getvalue().encode("utf-8-sig"), "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["source"] == "csv"
    assert response.json()["imported"] == 5
