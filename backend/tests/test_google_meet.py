# Iteration 5: Google Meet integration (event-type location gating, gcal_sync Meet creation, gcal body, emails, public booking w/ fake cred)
import asyncio
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

from conftest import BASE_URL, session_for

sys.path.insert(0, "/app/backend")
API = f"{BASE_URL}/api"
BENV = dotenv_values("/app/backend/.env")
for _k, _v in BENV.items():
    os.environ.setdefault(_k, _v)
mdb = MongoClient(BENV["MONGO_URL"])[BENV["DB_NAME"]]
MEET = "https://meet.google.com/abc-defg-hij"
STATE = {"bookings": []}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(scope="module")
def host():
    return session_for("host+clerk_test@example.com")


@pytest.fixture(scope="module")
def ctx(host):
    me = host.get(f"{API}/me").json()
    et = next(e for e in host.get(f"{API}/event-types").json() if e["slug"] == "30min")
    STATE["orig_locations"] = et.get("locations") or []
    STATE["et_id"] = et["id"]
    yield {"uid": me["user_id"], "et": et}
    # cleanup: restore locations, remove fake credential, cancel test bookings
    mdb.event_types.update_one({"id": et["id"]}, {"$set": {"locations": STATE["orig_locations"]}})
    mdb.credentials.delete_one({"user_id": me["user_id"], "provider": "google", "access_token": "fake"})
    for uid in STATE["bookings"]:
        requests.post(f"{API}/public/bookings/{uid}/cancel", json={"reason": "TEST cleanup"})


def add_fake_cred(uid):
    mdb.credentials.update_one({"user_id": uid, "provider": "google"}, {"$set": {
        "user_id": uid, "provider": "google", "access_token": "fake", "refresh_token": "fake",
        "expires_at": time.time() + 86400, "email": "host@gmail.test", "invalid": False}}, upsert=True)


# --- 1. gating without credential ---
def test_patch_google_meet_rejected_without_credential(host, ctx):
    assert mdb.credentials.find_one({"user_id": ctx["uid"], "provider": "google"}) is None
    st = host.get(f"{API}/integrations/google/status").json()
    assert st["connected"] is False
    r = host.patch(f"{API}/event-types/{ctx['et']['id']}", json={"locations": STATE["orig_locations"] + [{"type": "google_meet", "value": ""}]})
    assert r.status_code == 400
    assert r.json()["detail"] == "Connect Google Calendar on the Apps page to use Google Meet"


# --- 2. with fake credential ---
def test_patch_google_meet_allowed_with_credential(host, ctx):
    add_fake_cred(ctx["uid"])
    st = host.get(f"{API}/integrations/google/status").json()
    assert st["connected"] is True and st["email"] == "host@gmail.test"
    r = host.patch(f"{API}/event-types/{ctx['et']['id']}", json={"locations": [{"type": "google_meet", "value": ""}]})
    assert r.status_code == 200, r.text
    et = next(e for e in host.get(f"{API}/event-types").json() if e["id"] == ctx["et"]["id"])
    assert [l["type"] for l in et["locations"]] == ["google_meet"]


def test_public_booking_with_fake_credential_succeeds(ctx):
    now = datetime.now(timezone.utc)
    r = requests.get(f"{API}/public/slots", params={"username": "testhost", "slug": "30min",
                                                     "start": iso(now + timedelta(days=5)), "end": iso(now + timedelta(days=19))})
    assert r.status_code == 200, r.text
    sl = r.json()["slots"]
    assert sl, "no slots"
    b = requests.post(f"{API}/public/bookings", json={"username": "testhost", "slug": "30min", "start": sl[-3],
                                                      "name": "TEST_Meet Attendee", "email": "delivered@resend.dev", "timezone": "UTC"})
    assert b.status_code == 200, b.text
    bk = b.json()
    STATE["bookings"].append(bk["uid"])
    assert bk["status"] == "accepted"
    assert bk["location"] == {"type": "google_meet", "label": "Google Meet", "value": ""}
    time.sleep(4)
    pub = requests.get(f"{API}/public/bookings/{bk['uid']}")
    assert pub.status_code == 200
    pb = pub.json()["booking"]
    assert pb["status"] == "accepted" and pb["location"]["type"] == "google_meet" and pb["location"]["value"] == ""
    STATE["meet_booking"] = bk


# --- 3. gcal_sync unit tests (in-process, mocked create_event + db) ---
class FakeColl:
    def __init__(self):
        self.calls = []

    async def update_one(self, q, u):
        self.calls.append((q, u))


class FakeDB:
    def __init__(self):
        self.bookings = FakeColl()


def _booking(host_ids, loc_type="google_meet"):
    return {"uid": "TEST_u1", "status": "accepted", "host_ids": host_ids, "title": "T", "description": "",
            "attendee": {"name": "A", "email": "a@x.com", "timezone": "UTC"}, "guests": [],
            "start_time": "2030-01-01T10:00:00Z", "end_time": "2030-01-01T10:30:00Z", "responses": [],
            "location": {"type": loc_type, "label": "Google Meet", "value": ""}}


def _run_sync(monkeypatch, booking):
    import server
    calls = []

    async def fake_create(uid, b, desc, meet=False, location=""):
        calls.append({"uid": uid, "meet": meet, "location": location})
        return {"id": f"ev{len(calls)}", "meet_url": MEET if meet else None}
    fdb = FakeDB()
    monkeypatch.setattr(server.gcal_client, "create_event", fake_create)
    monkeypatch.setattr(server, "db", fdb)
    asyncio.run(server.gcal_sync([booking], "create"))
    return calls, fdb.bookings.calls


def test_gcal_sync_single_host_meet(monkeypatch):
    b = _booking(["h1"])
    calls, updates = _run_sync(monkeypatch, b)
    assert calls == [{"uid": "h1", "meet": True, "location": ""}]
    assert len(updates) == 1
    s = updates[0][1]["$set"]
    assert s["location"]["value"] == MEET and s["location"]["type"] == "google_meet"
    assert s["gcal_events"] == [{"user_id": "h1", "event_id": "ev1"}]
    assert b["location"]["value"] == MEET


def test_gcal_sync_collective_meet(monkeypatch):
    calls, updates = _run_sync(monkeypatch, _booking(["h1", "h2"]))
    assert calls[0] == {"uid": "h1", "meet": True, "location": ""}
    assert calls[1] == {"uid": "h2", "meet": False, "location": MEET}
    s = updates[0][1]["$set"]
    assert s["location"]["value"] == MEET and len(s["gcal_events"]) == 2


def test_gcal_sync_non_meet_location(monkeypatch):
    calls, updates = _run_sync(monkeypatch, _booking(["h1"], "phone"))
    assert calls == [{"uid": "h1", "meet": False, "location": ""}]
    assert "location" not in updates[0][1]["$set"]


# --- 4. GoogleCalendar.create_event body / params (httpx mocked) ---
def test_create_event_conference_body(monkeypatch):
    import gcal
    captured = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "ev1", "conferenceData": {"entryPoints": [{"entryPointType": "video", "uri": MEET}]}}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, params=None, json=None, headers=None):
            captured.update(url=url, params=params, json=json, headers=headers)
            return Resp()
    monkeypatch.setattr(gcal.httpx, "AsyncClient", FakeClient)
    gc = gcal.GoogleCalendar(None)

    async def tok(uid):
        return "tkn"
    monkeypatch.setattr(gc, "_token", tok)
    res = asyncio.run(gc.create_event("h1", _booking(["h1"]), "desc", meet=True))
    assert res == {"id": "ev1", "meet_url": MEET}
    assert captured["url"].endswith("/calendars/primary/events")
    assert captured["params"]["conferenceDataVersion"] == 1
    cr = captured["json"]["conferenceData"]["createRequest"]
    assert cr["conferenceSolutionKey"]["type"] == "hangoutsMeet" and cr["requestId"] == "TEST_u1"
    assert "location" not in captured["json"]
    # without meet: no conferenceData
    asyncio.run(gc.create_event("h1", _booking(["h1"]), "desc", meet=False, location=MEET))
    assert "conferenceData" not in captured["json"] and "conferenceDataVersion" not in captured["params"]
    assert captured["json"]["location"] == MEET


# --- 5. emails ---
def test_email_render_join_google_meet():
    import emails
    b = _booking(["h1"])
    b["location"]["value"] = MEET
    subj, html = emails.render("confirmed", b, {"name": "Host"}, "UTC", "https://app.example", False, {})
    assert f'href="{MEET}"' in html and "Join Google Meet" in html
    emails._assert_safe_email(subj, html)


def test_email_render_meet_without_link():
    import emails
    subj, html = emails.render("confirmed", _booking(["h1"]), {"name": "Host"}, "UTC", "https://app.example", False, {})
    assert "Google Meet" in html and "Join Google Meet" not in html
    emails._assert_safe_email(subj, html)


def test_render_custom_join_google_meet():
    import emails
    b = _booking(["h1"])
    b["location"]["value"] = MEET
    step = {"trigger": "before_1h", "subject": "Reminder {EVENT_NAME}", "body": "See you at {LOCATION}"}
    subj, html = emails.render_custom(step, b, {"name": "Host"}, "https://app.example")
    assert f'href="{MEET}"' in html and "Join Google Meet" in html
    emails._assert_safe_email(subj, html)
