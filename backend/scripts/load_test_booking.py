"""50 concurrent bookings for the last 5 seats of a station. Uses only the public HTTP API.

Reset order matters for repeatability:
  1) cancel prior test bookings (releases quota on every station they touched),
  2) then set open_quota = 5,
  3) assert the clean state, then race.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

STATION_ID = "33333333-3333-4333-8333-333333333333"
CST = timezone(timedelta(hours=8))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000/api/v1")
    args = parser.parse_args()
    base = args.base_url
    client = httpx.Client(base_url=base, timeout=30.0)

    login = client.post(
        "/auth/login", json={"username": "zhang.wei", "password": "Demo@1806"}
    )
    if login.status_code != 200:
        print("login failed", login.status_code, login.text)
        return 1
    client.headers["Authorization"] = "Bearer " + login.json()["access_token"]

    # Gather the 50 candidate ids first; their active bookings must be cancelled
    # before the station quota is reset (cancel adds quota back).
    candidates = []
    page = 1
    while True:
        data = client.get(
            "/candidates",
            params={"source_channel": "seed-loadtest", "page": page, "page_size": 100},
        ).json()
        candidates.extend(data["items"])
        if len(candidates) >= data["total"] or not data["items"]:
            break
        page += 1
    if len(candidates) < 50:
        print(f"not enough loadtest candidates: {len(candidates)}")
        return 1
    candidates = candidates[:50]

    all_slots = client.get(
        "/interview-slots", params={"station_id": STATION_ID, "page_size": 100}
    ).json()["items"]
    slot = next((s for s in all_slots if s["capacity"] >= 50), None)
    if slot is None:
        day = datetime.now(CST).date() + timedelta(days=1)
        start = datetime.combine(day, datetime.min.time().replace(hour=10), tzinfo=CST)
        end = start + timedelta(hours=2)
        created = client.post(
            "/interview-slots",
            json={
                "station_id": STATION_ID,
                "slot_start": start.isoformat(),
                "slot_end": end.isoformat(),
                "capacity": 50,
            },
        )
        if created.status_code != 201:
            print("create slot failed", created.status_code, created.text)
            return 1
        slot = created.json()

    # Step 1: cancel historical bookings, including active bookings held by any
    # of the 50 candidates (they may be at a different station from a prior run).
    for b in client.get(
        "/bookings", params={"station_id": STATION_ID, "page_size": 200}
    ).json()["items"]:
        if b["slot_id"] == slot["id"] and b["status"] == "booked":
            cancelled = client.post(
                f"/bookings/{b['id']}/cancel", json={"reason": "load-test reset"}
            )
            if cancelled.status_code != 200:
                print("cancel old slot booking failed", cancelled.status_code, cancelled.text)
                return 1
    for c in candidates:
        detail = client.get(f"/candidates/{c['id']}").json()
        if detail.get("active_booking"):
            cancelled = client.post(
                f"/bookings/{detail['active_booking']['id']}/cancel",
                json={"reason": "load-test reset"},
            )
            if cancelled.status_code != 200:
                print("cancel candidate booking failed", cancelled.status_code, cancelled.text)
                return 1

    # Step 2: only now pin the quota to exactly 5.
    resp = client.patch(f"/stations/{STATION_ID}", json={"open_quota": 5})
    if resp.status_code != 200:
        print("reset quota failed", resp.status_code, resp.text)
        return 1

    # Step 3: assert a clean start state before the race.
    station = client.get(f"/stations/{STATION_ID}").json()
    slot = next(
        (
            s
            for s in client.get(
                "/interview-slots", params={"station_id": STATION_ID, "page_size": 100}
            ).json()["items"]
            if s["id"] == slot["id"]
        ),
        None,
    )
    if station["open_quota"] != 5 or slot is None or slot["booked_count"] != 0 or slot["remaining"] < 5:
        print(
            "precondition failed",
            json.dumps(
                {
                    "open_quota": station["open_quota"],
                    "slot": slot,
                    "expected": "open_quota==5, booked_count==0, remaining>=5",
                },
                ensure_ascii=False,
            ),
        )
        return 1

    def attempt(candidate_id: str) -> int:
        with httpx.Client(base_url=base, timeout=30.0) as c:
            r = c.post(
                "/bookings",
                headers={"Authorization": client.headers["Authorization"]},
                json={
                    "candidate_id": candidate_id,
                    "station_id": STATION_ID,
                    "slot_id": slot["id"],
                },
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=50) as pool:
        statuses = list(pool.map(attempt, [c["id"] for c in candidates]))

    succeeded = sum(1 for s in statuses if s == 201)
    failed_409 = sum(1 for s in statuses if s == 409)
    final_quota = client.get(f"/stations/{STATION_ID}").json()["open_quota"]
    slot_after = next(
        (
            s
            for s in client.get(
                "/interview-slots", params={"station_id": STATION_ID, "page_size": 100}
            ).json()["items"]
            if s["id"] == slot["id"]
        ),
        slot,
    )
    result = {
        "attempted": 50,
        "succeeded": succeeded,
        "failed": 50 - succeeded,
        "conflict_quota_exhausted": failed_409,
        "http_201": succeeded,
        "http_409": failed_409,
        "oversold": max(0, slot_after["booked_count"] - slot_after["capacity"]) + max(0, -final_quota),
        "final_open_quota": final_quota,
        "slot_booked_count": slot_after["booked_count"],
        "passed": succeeded == 5 and failed_409 == 45 and final_quota == 0 and slot_after["booked_count"] == 5,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
