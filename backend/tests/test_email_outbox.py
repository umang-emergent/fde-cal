# Iteration 7: email outbox - test-address skip, queue-wide 429 pause, stale recovery, attempts/MAX_ATTEMPTS.
# emails.deliver is ALWAYS mocked in unit tests; live tests only use test addresses (must be 'skipped', never sent).
import asyncio
import os
import sys
import time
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
HOST_EMAIL = "host+clerk_test@example.com"
REAL = "TEST_unit@unit-test.invalid"  # not a "test address" per regex -> pending; only ever sent to the mock


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now():
    return datetime.now(timezone.utc)


def slots(params, d0=4, d1=20):
    r = requests.get(f"{API}/public/slots", params={**params, "start": iso(now() + timedelta(days=d0)), "end": iso(now() + timedelta(days=d1))})
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def outbox_docs(uid, wait_kinds, timeout=15):
    t0 = time.time()
    docs = []
    while time.time() - t0 < timeout:
        docs = list(mdb.email_outbox.find({"booking_uid": uid}, {"_id": 0, "html": 0}))
        if set(wait_kinds) <= {(d["kind"], d["to"]) for d in docs}:
            return docs
        time.sleep(0.5)
    return docs


def run_unit(body):
    """Run `body(box, db, ob, calls, script)` against a throwaway DB with emails.deliver mocked."""
    import outbox as ob
    from motor.motor_asyncio import AsyncIOMotorClient
    name = f"{BENV['DB_NAME']}_t1_obx_{uuid.uuid4().hex[:8]}"

    async def go():
        db = AsyncIOMotorClient(BENV["MONGO_URL"])[name]
        box = ob.EmailOutbox(db)
        calls, script = [], []

        async def fake(**kw):
            calls.append(kw["to"] + "|" + kw["subject"])
            item = script.pop(0) if script else (True, "", "pid")
            if callable(item):
                return item()
            return item
        orig, gap, ra = ob.emails.deliver, ob.SEND_GAP_SECONDS, ob.emails.last_retry_after
        ob.emails.deliver, ob.SEND_GAP_SECONDS, ob.emails.last_retry_after = fake, 0, None
        try:
            await body(box, db, ob, calls, script)
        finally:
            ob.emails.deliver, ob.SEND_GAP_SECONDS, ob.emails.last_retry_after = orig, gap, ra
            await db.client.drop_database(name)
    asyncio.run(go())


# ---------- customer case (read only) ----------
def test_customer_case_emails_sent_readonly():
    docs = list(mdb.email_outbox.find({"booking_uid": "NukEA17UQmjWKkUCE7AxbA"}, {"_id": 0, "html": 0}))
    got = {(d["kind"], d["to"], d["status"], d["provider_id"]) for d in docs}
    assert ("confirmed", "vishal.t@emergent.sh", "sent", "01a23d8a-1f8d-7719-815a-5d2e9d82c140") in got
    assert ("confirmed_host", "neeraj@emergent.sh", "sent", "01a23d8a-232b-7e34-bfa4-e66e7cc977ab") in got


# ---------- test-address detection ----------
@pytest.mark.parametrize("addr", ["delivered@resend.dev", "delivered+g1@resend.dev", HOST_EMAIL, "x@example.org",
                                  "x@example.net", "a@gmail.test", "DELIVERED@RESEND.DEV"])
def test_test_address_regex_matches(addr):
    import outbox as ob
    assert ob.TEST_ADDRESS.search(addr)


@pytest.mark.parametrize("addr", ["neeraj@emergent.sh", "vishal.t@emergent.sh", "a@example.com.au", "x@test.com", "x@resend.dev.io"])
def test_test_address_regex_not_real(addr):
    import outbox as ob
    assert not ob.TEST_ADDRESS.search(addr)


def test_clerk_test_on_other_domain_is_skipped():
    """Brief says '+clerk_test@' addresses are skipped; regex anchors '+clerk_test@' with $ so it only works on @example.*"""
    import outbox as ob
    assert ob.TEST_ADDRESS.search("someone+clerk_test@gmail.com"), "+clerk_test@<other domain> is NOT skipped (regex `\\+clerk_test@$` can never match)"


def test_enqueue_test_address_skipped_no_deliver():
    async def body(box, db, ob, calls, script):
        jid = await box.enqueue(to="delivered@resend.dev", subject="TEST", html="<p>s</p>", kind="confirmed")
        assert await box.process_due() == 0
        d = await db.email_outbox.find_one({"id": jid})
        assert d["status"] == "skipped" and d["attempts"] == 0 and d["provider_id"] is None
        assert calls == []
    run_unit(body)


# ---------- 429: queue-wide pause, attempts preserved, oldest first ----------
def test_rate_limit_pauses_whole_queue_then_oldest_first():
    async def body(box, db, ob, calls, script):
        older = await box.enqueue(to=REAL, subject="OLD", html="<p>o</p>", kind="confirmed")
        newer = await box.enqueue(to=REAL, subject="NEW", html="<p>n</p>", kind="confirmed")
        t = now()
        # insert order newer-first is irrelevant; force distinct created_at (iso has 1s resolution)
        await db.email_outbox.update_one({"id": older}, {"$set": {"created_at": iso(t - timedelta(seconds=60))}})
        await db.email_outbox.update_one({"id": newer}, {"$set": {"created_at": iso(t - timedelta(seconds=30))}})
        script[:] = [(False, "rate_limited", "429 rate limit")]
        assert await box.process_due() == 0
        assert calls == [f"{REAL}|OLD"], calls  # stopped after first 429, oldest claimed first
        j = await db.email_outbox.find_one({"id": older})
        assert j["status"] == "pending" and j["attempts"] == 0 and j["rate_limited_count"] == 1, j
        assert box.paused_until and 8 <= (box.paused_until - now()).total_seconds() <= 10.5
        # while paused: no deliver calls at all
        assert await box.process_due() == 0 and len(calls) == 1
        # second consecutive 429 -> 20s
        box.paused_until = now() - timedelta(seconds=1)
        script[:] = [(False, "rate_limited", "429 again")]
        await box.process_due()
        assert 18 <= (box.paused_until - now()).total_seconds() <= 20.5
        assert (await db.email_outbox.find_one({"id": older}))["rate_limited_count"] == 2
        # pause over -> oldest sent first, then newer
        box.paused_until = now() - timedelta(seconds=1)
        script[:] = [(True, "", "p-old"), (True, "", "p-new")]
        assert await box.process_due() == 2
        assert calls[-2:] == [f"{REAL}|OLD", f"{REAL}|NEW"], calls
        assert box.paused_until is None and box._rate_hits == 0
        j = await db.email_outbox.find_one({"id": older})
        assert j["status"] == "sent" and j["attempts"] == 1 and j["provider_id"] == "p-old" and j["last_error"] is None
    run_unit(body)


def test_rate_limit_respects_retry_after():
    async def body(box, db, ob, calls, script):
        await box.enqueue(to=REAL, subject="RA", html="<p>r</p>", kind="confirmed")

        def r429():
            ob.emails.last_retry_after = 7.0
            return (False, "rate_limited", "429")
        script[:] = [r429]
        await box.process_due()
        assert 5.5 <= (box.paused_until - now()).total_seconds() <= 7.5
    run_unit(body)


def test_rate_limit_backoff_capped_300():
    async def body(box, db, ob, calls, script):
        await box.enqueue(to=REAL, subject="CAP", html="<p>c</p>", kind="confirmed")
        for _ in range(8):
            box.paused_until = now() - timedelta(seconds=1)
            script[:] = [(False, "rate_limited", "429")]
            await box.process_due()
        assert 298 <= (box.paused_until - now()).total_seconds() <= 300.5
    run_unit(body)


# ---------- exceptions & stale 'sending' recovery ----------
def test_deliver_exception_is_retryable():
    async def body(box, db, ob, calls, script):
        jid = await box.enqueue(to=REAL, subject="EXC", html="<p>e</p>", kind="confirmed")

        def boom():
            raise RuntimeError("connection reset mid-send")
        script[:] = [boom]
        await box.process_due()  # must not raise
        j = await db.email_outbox.find_one({"id": jid})
        assert j["status"] == "pending" and j["attempts"] == 1 and "connection reset" in j["last_error"]
        assert j["next_attempt_at"] > iso(now())
    run_unit(body)


def test_recover_stale_sending():
    async def body(box, db, ob, calls, script):
        stale = await box.enqueue(to=REAL, subject="STALE", html="<p>s</p>", kind="confirmed")
        fresh = await box.enqueue(to=REAL, subject="FRESH", html="<p>f</p>", kind="confirmed")
        await db.email_outbox.update_one({"id": stale}, {"$set": {"status": "sending", "attempts": 1, "claimed_at": iso(now() - timedelta(minutes=3))}})
        await db.email_outbox.update_one({"id": fresh}, {"$set": {"status": "sending", "attempts": 1, "claimed_at": iso(now() - timedelta(seconds=30))}})
        assert await box.process_due() == 1
        assert (await db.email_outbox.find_one({"id": stale}))["status"] == "sent"
        assert (await db.email_outbox.find_one({"id": fresh}))["status"] == "sending"  # in-flight claim untouched
        assert calls == [f"{REAL}|STALE"]
    run_unit(body)


# ---------- permanent / MAX_ATTEMPTS / backoff with AFTER document ----------
def test_permanent_and_max_attempts():
    async def body(box, db, ob, calls, script):
        p = await box.enqueue(to=REAL, subject="P", html="<p>p</p>", kind="confirmed")
        script[:] = [(False, "permanent", "422 invalid to")]
        await box.process_due()
        j = await db.email_outbox.find_one({"id": p})
        assert j["status"] == "failed" and j["attempts"] == 1 and "422" in j["last_error"]
        # attempts MAX-2 -> this is attempt MAX-1 -> still pending
        a = await box.enqueue(to=REAL, subject="A", html="<p>a</p>", kind="confirmed")
        await db.email_outbox.update_one({"id": a}, {"$set": {"attempts": ob.MAX_ATTEMPTS - 2}})
        script[:] = [(False, "503", "503")]
        await box.process_due()
        j = await db.email_outbox.find_one({"id": a})
        assert j["status"] == "pending" and j["attempts"] == ob.MAX_ATTEMPTS - 1
        # attempt MAX -> failed, never exceeds MAX
        await db.email_outbox.update_one({"id": a}, {"$set": {"next_attempt_at": iso(now())}})
        script[:] = [(False, "503", "503")]
        await box.process_due()
        j = await db.email_outbox.find_one({"id": a})
        assert j["status"] == "failed" and j["attempts"] == ob.MAX_ATTEMPTS
    run_unit(body)


def test_retry_backoff_steps_use_after_attempts():
    async def body(box, db, ob, calls, script):
        jid = await box.enqueue(to=REAL, subject="B", html="<p>b</p>", kind="confirmed")
        waits = []
        for _ in range(3):
            script[:] = [(False, "503", "503")]
            t = now()
            await box.process_due()
            j = await db.email_outbox.find_one({"id": jid})
            waits.append(round((datetime.strptime(j["next_attempt_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - t).total_seconds()))
            await db.email_outbox.update_one({"id": jid}, {"$set": {"next_attempt_at": iso(now())}})
        assert j["attempts"] == 3
        assert [abs(w - e) <= 1 for w, e in zip(waits, [5, 10, 20])] == [True] * 3, waits
    run_unit(body)


# ---------- live (test addresses only -> must be skipped, no provider call) ----------
@pytest.fixture(scope="module")
def host():
    return session_for(HOST_EMAIL)


@pytest.fixture(scope="module")
def created():
    c = {"bookings": [], "ets": []}
    yield c
    h = session_for(HOST_EMAIL)
    for bid in c["bookings"]:
        h.post(f"{API}/bookings/{bid}/cancel", json={"reason": "TEST cleanup"})
    for eid in c["ets"]:
        h.delete(f"{API}/event-types/{eid}")


def _assert_all_skipped(docs):
    assert docs, "no outbox docs"
    for d in docs:
        assert d["status"] == "skipped" and d["attempts"] == 0 and d["provider_id"] is None and d["sent_at"] is None, d


def test_live_booking_and_cancel_skipped(created):
    sl = slots({"username": "testhost", "slug": "30min"})
    r = requests.post(f"{API}/public/bookings", json={"username": "testhost", "slug": "30min", "start": sl[-2],
                                                      "name": "TEST_OutboxSkip", "email": "delivered@resend.dev", "timezone": "UTC",
                                                      "guests": ["delivered+g1@resend.dev"]})
    assert r.status_code == 200, r.text
    b = r.json()
    created["bookings"].append(b["id"])
    docs = outbox_docs(b["uid"], [("confirmed", "delivered@resend.dev"), ("confirmed", "delivered+g1@resend.dev"), ("confirmed_host", HOST_EMAIL)])
    assert len(docs) == 3, docs
    time.sleep(2)
    _assert_all_skipped(list(mdb.email_outbox.find({"booking_uid": b["uid"]}, {"_id": 0, "html": 0})))
    r = requests.post(f"{API}/public/bookings/{b['uid']}/cancel", json={"reason": "TEST skip"})
    assert r.status_code == 200, r.text
    docs = outbox_docs(b["uid"], [("cancelled", "delivered@resend.dev"), ("cancelled_host", HOST_EMAIL)])
    assert {"cancelled", "cancelled_host"} <= {d["kind"] for d in docs}, docs
    _assert_all_skipped(docs)


def test_live_requires_confirmation_kind_request_host(host, created):
    r = host.post(f"{API}/event-types", json={"title": "TEST Outbox Confirm", "slug": f"test-obx-{uuid.uuid4().hex[:6]}", "length": 15})
    assert r.status_code == 200, r.text
    et = r.json()
    created["ets"].append(et["id"])
    assert host.patch(f"{API}/event-types/{et['id']}", json={"requires_confirmation": True}).status_code == 200
    sl = slots({"username": "testhost", "slug": et["slug"]})
    r = requests.post(f"{API}/public/bookings", json={"username": "testhost", "slug": et["slug"], "start": sl[-5],
                                                      "name": "TEST_OutboxReq", "email": "delivered@resend.dev", "timezone": "UTC"})
    assert r.status_code == 200 and r.json()["status"] == "pending", r.text
    created["bookings"].append(r.json()["id"])
    docs = outbox_docs(r.json()["uid"], [("requested", "delivered@resend.dev"), ("request_host", HOST_EMAIL)])
    assert sorted(d["kind"] for d in docs) == ["request_host", "requested"], docs
    _assert_all_skipped(docs)
