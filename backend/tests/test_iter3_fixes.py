# Iteration 3: retest of iteration-2 fixes (workflow rollback, render_custom URL strip, team host email privacy, recurring reschedule)
import asyncio
import os
import sys
import uuid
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
CANCEL = []
AV = [[] if d in (0, 6) else [{"start": "09:00", "end": "17:00"}] for d in range(7)]


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slots(params, d0=3, d1=17):
    now = datetime.now(timezone.utc)
    r = requests.get(f"{API}/public/slots", params={**params, "start": iso(now + timedelta(days=d0)), "end": iso(now + timedelta(days=d1))})
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def book(body, name="TEST_Attendee"):
    r = requests.post(f"{API}/public/bookings", json={"name": name, "email": "delivered@resend.dev", "timezone": "UTC", **body})
    if r.status_code == 200:
        CANCEL.append(r.json()["uid"])
    return r


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CANCEL:
        requests.post(f"{API}/public/bookings/{uid}/cancel", json={"reason": "TEST cleanup", "all_remaining": True})


@pytest.fixture(scope="module")
def owner():
    s = session_for("t1hostb+clerk_test@example.com")
    me = s.get(f"{API}/me").json()
    if not me.get("completed_onboarding"):
        s.post(f"{API}/me/onboarding", json={"name": "TEST Host B", "username": "test_t1hostb", "timezone": "UTC", "availability": AV})
    return s


# render_custom: URLs stripped after substitution
def test_render_custom_strips_injected_url():
    import emails
    step = {"trigger": "before_1h", "subject": "Hi {ATTENDEE_NAME}", "body": "Hello {ATTENDEE_NAME}, see you"}
    b = {"uid": "u1", "attendee": {"name": "Bob https://x.example/phish www.evil.example", "timezone": "UTC"},
         "start_time": "2030-01-01T10:00:00Z", "end_time": "2030-01-01T10:30:00Z", "title": "Meet between A and B", "location": {}}
    subj, html = emails.render_custom(step, b, {"name": "Host"}, "https://app.example")
    assert "x.example" not in subj and "evil.example" not in subj
    assert "x.example" not in html and "evil.example" not in html
    assert "Bob" in subj and "https://app.example/booking/u1" in html


# run_workflows: failed send rolls back workflow_sent
def test_workflow_rollback_on_failed_send(owner):
    et = next(e for e in owner.get(f"{API}/event-types").json() if e["slug"] == "15min")
    wf = et["workflows"]
    for w in wf:
        w["enabled"] = w["trigger"] == "before_1h"
    assert owner.patch(f"{API}/event-types/{et['id']}", json={"workflows": wf}).status_code == 200
    try:
        r = book({"username": "test_t1hostb", "slug": "15min", "start": slots({"username": "test_t1hostb", "slug": "15min"})[-2]})
        assert r.status_code == 200, r.text
        uid = r.json()["uid"]
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        mdb.bookings.update_one({"uid": uid}, {"$set": {"start_time": iso(now + timedelta(minutes=30)),
                                                        "end_time": iso(now + timedelta(minutes=45)),
                                                        "created_at": iso(now - timedelta(hours=3))}})
        import server

        # outbox model: a failed enqueue must roll back workflow_sent (nothing is written to the real outbox)
        async def fail(**kw):
            raise RuntimeError("TEST enqueue failure")
        orig = server.outbox.enqueue
        server.outbox.enqueue = fail
        try:
            async def go():
                from motor.motor_asyncio import AsyncIOMotorClient
                server.db = AsyncIOMotorClient(BENV["MONGO_URL"])[BENV["DB_NAME"]]
                await server.run_workflows()
            asyncio.run(go())
        finally:
            server.outbox.enqueue = orig
        assert "before_1h" not in (mdb.bookings.find_one({"uid": uid}).get("workflow_sent") or [])
        assert mdb.email_outbox.count_documents({"booking_uid": uid, "kind": "workflow_before_1h"}) == 0
        # real cron now succeeds and keeps it, no duplicate
        h = {"Authorization": f"Bearer {BENV['WEBHOOK_CRON_SECRET']}"}
        requests.post(f"{API}/cron/workflows", headers=h)
        import time
        time.sleep(6)
        assert mdb.bookings.find_one({"uid": uid})["workflow_sent"] == ["before_1h"]
        requests.post(f"{API}/cron/workflows", headers=h)
        time.sleep(4)
        assert mdb.bookings.find_one({"uid": uid})["workflow_sent"] == ["before_1h"]
        assert mdb.email_outbox.count_documents({"booking_uid": uid, "kind": "workflow_before_1h"}) == 1
    finally:
        for w in wf:
            w["enabled"] = False
        owner.patch(f"{API}/event-types/{et['id']}", json={"workflows": wf})


# team booking public payload hides host emails
def test_team_public_booking_hides_emails(owner):
    slug = f"test-t3-{uuid.uuid4().hex[:6]}"
    r = owner.post(f"{API}/teams", json={"name": "TEST_Team T3", "slug": slug})
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    try:
        r = owner.post(f"{API}/teams/{tid}/event-types", json={"title": "TEST rr", "slug": "t-rr", "length": 30, "scheduling_type": "round_robin"})
        assert r.status_code == 200, r.text
        owner.patch(f"{API}/event-types/{r.json()['id']}", json={"minimum_notice": 0})
        s = slots({"team": slug, "slug": "t-rr"})[5]
        b = book({"team": slug, "slug": "t-rr", "start": s})
        assert b.status_code == 200, b.text
        pb = requests.get(f"{API}/public/bookings/{b.json()['uid']}").json()
        assert pb["hosts"] and all(h["email"] is None for h in pb["hosts"])
        assert pb["user"]["email"] is None
        requests.post(f"{API}/public/bookings/{b.json()['uid']}/cancel", json={"reason": "TEST"})
    finally:
        owner.delete(f"{API}/teams/{tid}")


# personal booking still exposes host email
def test_personal_booking_keeps_email():
    s = slots({"username": "testhost", "slug": "30min"}, 4, 12)[3]
    r = book({"username": "testhost", "slug": "30min", "start": s})
    assert r.status_code == 200, r.text
    pb = requests.get(f"{API}/public/bookings/{r.json()['uid']}").json()
    assert pb["hosts"][0]["email"]


# reschedule one occurrence keeps recurring metadata
def test_reschedule_occurrence_keeps_series():
    sl = slots({"username": "testhost", "slug": "15min"}, 5, 12)
    bk = None
    for s in sl[40:80:3]:
        r = book({"username": "testhost", "slug": "15min", "start": s, "recurring_count": 3,
                  "responses": {"company": "TEST_Acme", "agree": True, "size": "1-10"}})
        if r.status_code == 200:
            bk = r.json()
            break
    assert bk, "could not book recurring"
    series = requests.get(f"{API}/public/bookings/{bk['uid']}").json()["series"]
    CANCEL.extend(x["uid"] for x in series)
    occ = next(x for x in series if x["uid"] != bk["uid"])
    occ_doc = mdb.bookings.find_one({"uid": occ["uid"]})
    new_start = next(s for s in slots({"username": "testhost", "slug": "15min", "reschedule_uid": occ["uid"]}, 5, 12)
                     if s not in [x["start_time"] for x in series] and s != occ["start_time"])
    r = book({"username": "testhost", "slug": "15min", "start": new_start, "reschedule_uid": occ["uid"],
              "responses": {"company": "TEST_Acme", "agree": True, "size": "1-10"}})
    assert r.status_code == 200, r.text
    nb = r.json()
    assert nb["recurring_id"] == bk["recurring_id"]
    assert nb["recurring_index"] == occ_doc["recurring_index"] and nb["recurring_count"] == 3
    s2 = requests.get(f"{API}/public/bookings/{nb['uid']}").json()["series"]
    print("series after reschedule:", [(x["status"], x["start_time"]) for x in s2])
    assert any(x["uid"] == nb["uid"] and x["status"] == "accepted" for x in s2)
