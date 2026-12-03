# Iteration 2: booking questions, recurring, teams (RR/collective), Google Calendar disabled state, workflows cron
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests
from dotenv import dotenv_values
from pymongo import MongoClient

from conftest import BASE_URL, session_for

API = f"{BASE_URL}/api"
BENV = dotenv_values("/app/backend/.env")
CRON_SECRET = BENV["WEBHOOK_CRON_SECRET"]
mdb = MongoClient(BENV["MONGO_URL"])[BENV["DB_NAME"]]
AV = [[] if d in (0, 6) else [{"start": "09:00", "end": "17:00"}] for d in range(7)]
CANCEL_UIDS = []


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slots(params, d0=3, d1=17):
    now = datetime.now(timezone.utc)
    r = requests.get(f"{API}/public/slots", params={**params, "start": iso(now + timedelta(days=d0)), "end": iso(now + timedelta(days=d1))})
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def pub_book(body):
    r = requests.post(f"{API}/public/bookings", json={"name": "TEST_Attendee", "email": "delivered@resend.dev", "timezone": "UTC", **body})
    if r.status_code == 200:
        CANCEL_UIDS.append(r.json()["uid"])
    return r


def onboard(email, username):
    s = session_for(email)
    me = s.get(f"{API}/me").json()
    if not me.get("completed_onboarding"):
        r = s.post(f"{API}/me/onboarding", json={"name": f"TEST {username}", "username": username, "timezone": "UTC", "availability": AV})
        assert r.status_code == 200, r.text
    return s


@pytest.fixture(scope="module")
def owner():
    return onboard("t1hostb+clerk_test@example.com", "test_t1hostb")


@pytest.fixture(scope="module")
def member():
    return onboard("t1memc+clerk_test@example.com", "test_t1memc")


@pytest.fixture(scope="module")
def outsider():
    return session_for("host+clerk_test@example.com")


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for uid in CANCEL_UIDS:
        requests.post(f"{API}/public/bookings/{uid}/cancel", json={"reason": "TEST cleanup"})


# ---------- booking questions + recurring (testhost 15min) ----------
class TestQuestionsRecurring:
    def _start(self):
        return slots({"username": "testhost", "slug": "15min"}, 5, 12)

    def test_event_config(self):
        r = requests.get(f"{API}/public/users/testhost/event-types/15min")
        et = r.json()["event_type"]
        ids = {f["id"]: f for f in et["booking_fields"]}
        assert ids["company"]["required"] and ids["agree"]["type"] == "checkbox"
        assert et["recurring"]["enabled"] and et["recurring"]["max_count"] == 3

    def test_required_enforced(self):
        s = self._start()[3]
        base = {"username": "testhost", "slug": "15min", "start": s}
        r = pub_book({**base, "responses": {"company": "TEST_Acme"}})
        assert r.status_code == 400 and "confirm" in r.json()["detail"].lower()
        r = pub_book({**base, "responses": {"agree": True}})
        assert r.status_code == 400 and "Company" in r.json()["detail"]
        r = pub_book({**base, "responses": {"company": "x", "agree": True, "size": "BOGUS"}})
        assert r.status_code == 400

    def test_recurring_series_and_cancel(self, outsider):
        bk = None
        for s in self._start()[10:40:3]:
            r = pub_book({"username": "testhost", "slug": "15min", "start": s, "recurring_count": 5,
                          "responses": {"company": "TEST_Acme", "agree": True, "size": "1-10"}})
            if r.status_code == 200:
                bk = r.json()
                break
        assert bk, "could not book recurring"
        assert bk["recurring_count"] == 3  # clamped to host max
        assert {x["label"]: x["value"] for x in bk["responses"]}["Company"] == "TEST_Acme"
        pb = requests.get(f"{API}/public/bookings/{bk['uid']}").json()
        series = pb["series"]
        assert len(series) == 3
        CANCEL_UIDS.extend(x["uid"] for x in series)
        t = [datetime.fromisoformat(x["start_time"].replace("Z", "+00:00")) for x in series]
        assert t[1] - t[0] == timedelta(weeks=1)
        rec = outsider.get(f"{API}/bookings", params={"status": "recurring"}).json()
        mine = [b for b in rec if b["recurring_id"] == bk["recurring_id"]]
        assert len(mine) == 3 and sorted(b["recurring_index"] for b in mine) == [0, 1, 2]
        assert any(x["label"] == "Company" for x in mine[0]["responses"])
        # cancel single
        r = requests.post(f"{API}/public/bookings/{series[0]['uid']}/cancel", json={"all_remaining": False})
        assert [x["status"] for x in r.json()["series"]] == ["cancelled", "accepted", "accepted"]
        # host cancels all remaining
        bid = next(b["id"] for b in mine if b["recurring_index"] == 1)
        r = outsider.post(f"{API}/bookings/{bid}/cancel", json={"all_remaining": True, "reason": "TEST"})
        assert r.status_code == 200
        st = [x["status"] for x in requests.get(f"{API}/public/bookings/{bk['uid']}").json()["series"]]
        assert st == ["cancelled"] * 3


# ---------- teams ----------
class TestTeams:
    state: dict = {}

    def test_create_invite_accept(self, owner, member):
        slug = f"test-t1-{uuid.uuid4().hex[:6]}"
        r = owner.post(f"{API}/teams", json={"name": "TEST_Team T1", "slug": slug})
        assert r.status_code == 200, r.text
        tid = r.json()["id"]
        self.state.update(tid=tid, slug=slug)
        assert owner.post(f"{API}/teams", json={"name": "dup", "slug": slug}).status_code == 409
        r = owner.post(f"{API}/teams/{tid}/invite", json={"email": "t1memc+clerk_test@example.com"})
        assert r.status_code == 200
        assert owner.post(f"{API}/teams/{tid}/invite", json={"email": "t1memc+clerk_test@example.com"}).status_code == 409
        inv = member.get(f"{API}/teams").json()["invites"]
        assert any(i["id"] == tid for i in inv)
        assert member.get(f"{API}/teams/{tid}").status_code == 404  # not accepted yet
        assert member.post(f"{API}/teams/{tid}/accept").status_code == 200
        t = member.get(f"{API}/teams/{tid}").json()
        assert t["my_role"] == "member" and sum(m["accepted"] for m in t["members"]) == 2

    def test_decline(self, owner):
        tid = self.state["tid"]
        dec = session_for("t1decl+clerk_test@example.com")
        dec.get(f"{API}/me")
        owner.post(f"{API}/teams/{tid}/invite", json={"email": "t1decl+clerk_test@example.com"})
        assert any(i["id"] == tid for i in dec.get(f"{API}/teams").json()["invites"])
        assert dec.post(f"{API}/teams/{tid}/decline").status_code == 200
        assert not any(m["email"] == "t1decl+clerk_test@example.com" for m in owner.get(f"{API}/teams/{tid}").json()["members"])

    def test_team_event_types_and_permissions(self, owner, member, outsider):
        tid = self.state["tid"]
        ids = {}
        for st in ("round_robin", "collective"):
            r = owner.post(f"{API}/teams/{tid}/event-types", json={"title": f"TEST {st}", "slug": f"t-{st.replace('_', '-')}", "length": 30, "scheduling_type": st})
            assert r.status_code == 200, r.text
            assert r.json()["user_id"] == f"team:{tid}"
            ids[st] = r.json()["id"]
            owner.patch(f"{API}/event-types/{ids[st]}", json={"minimum_notice": 0})
        self.state["ets"] = ids
        assert member.post(f"{API}/teams/{tid}/event-types", json={"title": "x", "length": 30}).status_code == 403
        assert member.patch(f"{API}/event-types/{ids['collective']}", json={"title": "hack"}).status_code == 404
        assert outsider.get(f"{API}/teams/{tid}").status_code == 404
        assert outsider.patch(f"{API}/event-types/{ids['collective']}", json={"title": "hack"}).status_code == 404
        pt = requests.get(f"{API}/public/teams/{self.state['slug']}").json()
        assert {e["slug"] for e in pt["event_types"]} == {"t-round-robin", "t-collective"}
        assert len(pt["members"]) == 2
        # owner's personal list must not include team ETs
        assert all(e.get("team_id") is None for e in owner.get(f"{API}/event-types").json())

    def test_round_robin_alternates(self, owner, member):
        sl = slots({"team": self.state["slug"], "slug": "t-round-robin"})
        hosts = []
        for s in sl[20:24]:
            r = pub_book({"team": self.state["slug"], "slug": "t-round-robin", "start": s})
            assert r.status_code == 200, r.text
            assert len(r.json()["host_ids"]) == 1
            hosts.append(r.json()["host_ids"][0])
        assert len(set(hosts)) == 2 and hosts.count(hosts[0]) == 2, hosts
        mid = member.get(f"{API}/me").json()["user_id"]
        mb = member.get(f"{API}/bookings").json()
        assert sum(1 for b in mb if b["team_id"] == self.state["tid"]) == hosts.count(mid)

    def test_collective_requires_all_free(self, owner, member):
        sl = slots({"team": self.state["slug"], "slug": "t-collective"})
        # block one slot on the member's personal 30min
        x = next(s for s in sl[40:] if s in slots({"username": "test_t1memc", "slug": "30min"}))
        r = pub_book({"username": "test_t1memc", "slug": "30min", "start": x})
        assert r.status_code == 200, r.text
        assert x not in slots({"team": self.state["slug"], "slug": "t-collective"})
        assert pub_book({"team": self.state["slug"], "slug": "t-collective", "start": x}).status_code == 409
        r = pub_book({"team": self.state["slug"], "slug": "t-collective", "start": sl[30]})
        assert r.status_code == 200, r.text
        assert len(r.json()["host_ids"]) == 2
        for s in (owner, member):
            assert any(b["uid"] == r.json()["uid"] for b in s.get(f"{API}/bookings").json())
        pb = requests.get(f"{API}/public/bookings/{r.json()['uid']}").json()
        assert len(pb["hosts"]) == 2 and pb["user"]["team_slug"] == self.state["slug"]

    def test_hosts_patch_and_remove_member(self, owner, member):
        tid, eid = self.state["tid"], self.state["ets"]["collective"]
        oid = owner.get(f"{API}/me").json()["user_id"]
        r = owner.patch(f"{API}/event-types/{eid}", json={"host_ids": [oid, "bogus"]})
        assert r.status_code == 200 and r.json()["host_ids"] == [oid]
        assert member.delete(f"{API}/teams/{tid}/members/t1hostb+clerk_test@example.com").status_code == 400  # owner
        assert owner.delete(f"{API}/teams/{tid}/members/t1memc+clerk_test@example.com").status_code == 200
        assert member.get(f"{API}/teams/{tid}").status_code == 404

    def test_zz_delete_team(self, owner):
        assert owner.delete(f"{API}/teams/{self.state['tid']}").status_code == 200
        assert requests.get(f"{API}/public/teams/{self.state['slug']}").status_code == 404


# ---------- google calendar disabled state ----------
class TestGoogle:
    def test_status_and_connect(self, outsider):
        st = outsider.get(f"{API}/integrations/google/status")
        # Google keys are now configured (iteration 4+): connect returns an auth URL instead of 503
        assert st.status_code == 200 and st.json()["configured"] is True and st.json()["connected"] is False
        assert outsider.get(f"{API}/integrations/google/connect").status_code == 200
        assert requests.get(f"{API}/integrations/google/status").status_code in (401, 403)


# ---------- workflows cron ----------
class TestWorkflows:
    def test_cron_auth(self):
        assert requests.post(f"{API}/cron/workflows").status_code == 401
        assert requests.post(f"{API}/cron/workflows", headers={"Authorization": "Bearer wrong"}).status_code == 401

    def test_before_1h_sent_once(self, owner):
        et = next(e for e in owner.get(f"{API}/event-types").json() if e["slug"] == "15min")
        wf = et["workflows"]
        for w in wf:
            w["enabled"] = w["trigger"] == "before_1h"
        assert owner.patch(f"{API}/event-types/{et['id']}", json={"workflows": wf}).status_code == 200
        s = slots({"username": "test_t1hostb", "slug": "15min"})[-1]
        r = pub_book({"username": "test_t1hostb", "slug": "15min", "start": s})
        assert r.status_code == 200, r.text
        uid = r.json()["uid"]
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        mdb.bookings.update_one({"uid": uid}, {"$set": {"start_time": iso(now + timedelta(minutes=30) + timedelta(seconds=7)),
                                                        "end_time": iso(now + timedelta(minutes=45)),
                                                        "created_at": iso(now - timedelta(hours=3))}})
        r = requests.post(f"{API}/cron/workflows", headers={"Authorization": f"Bearer {CRON_SECRET}"})
        assert r.status_code == 200 and r.json()["ok"]
        time.sleep(6)
        doc = mdb.bookings.find_one({"uid": uid})
        assert doc["workflow_sent"] == ["before_1h"]
        requests.post(f"{API}/cron/workflows", headers={"Authorization": f"Bearer {CRON_SECRET}"})
        time.sleep(4)
        assert mdb.bookings.find_one({"uid": uid})["workflow_sent"] == ["before_1h"]
        for w in wf:
            w["enabled"] = False
        owner.patch(f"{API}/event-types/{et['id']}", json={"workflows": wf})
