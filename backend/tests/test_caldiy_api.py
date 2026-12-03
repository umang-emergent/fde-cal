"""Cal.diy backend regression tests: auth, onboarding, event types, schedules, slots, bookings, webhooks, isolation."""
from datetime import datetime, timedelta, timezone
import pytest
import requests

from conftest import BASE_URL

API = f"{BASE_URL}/api"


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_slots(username, slug, days=21):
    now = datetime.now(timezone.utc)
    r = requests.get(f"{API}/public/slots", params={"username": username, "slug": slug,
                                                    "start": iso(now), "end": iso(now + timedelta(days=days))})
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def book(slug, start, username="test_t1hostb", **kw):
    payload = {"username": username, "slug": slug, "start": start, "name": "TEST Attendee",
               "email": "delivered@resend.dev", "timezone": "UTC", **kw}
    return requests.post(f"{API}/public/bookings", json=payload)


# ---- auth ----
class TestAuth:
    def test_root(self):
        r = requests.get(f"{API}/")
        assert r.status_code == 200 and "Cal" in r.json()["message"]

    @pytest.mark.parametrize("path", ["/me", "/event-types", "/schedules", "/bookings", "/webhooks"])
    def test_no_token_401(self, path):
        assert requests.get(f"{API}{path}").status_code == 401

    def test_bad_token_401(self):
        r = requests.get(f"{API}/me", headers={"Authorization": "Bearer garbage"})
        assert r.status_code == 401

    def test_me_onboarded(self, host_b):
        me = host_b.get(f"{API}/me").json()
        assert me["username"] == "test_t1hostb" and me["completed_onboarding"] is True
        assert "_id" not in me


# ---- onboarding / username ----
class TestOnboarding:
    def test_default_event_types(self, host_b):
        ets = host_b.get(f"{API}/event-types").json()
        slugs = {e["slug"]: e for e in ets}
        assert {"15min", "30min", "secret"} <= set(slugs)
        assert slugs["secret"]["hidden"] is True

    def test_username_taken(self, host_b):
        r = host_b.get(f"{API}/username-available", params={"username": "testhost"}).json()
        assert r["available"] is False

    def test_username_reserved(self, host_b):
        assert host_b.get(f"{API}/username-available", params={"username": "settings"}).json()["available"] is False

    def test_username_free(self, host_b):
        assert host_b.get(f"{API}/username-available", params={"username": "test_free_name_xyz"}).json()["available"] is True


# ---- event types CRUD ----
class TestEventTypes:
    def test_crud(self, host_b):
        r = host_b.post(f"{API}/event-types", json={"title": "TEST Demo Call", "length": 45})
        assert r.status_code == 200, r.text
        et = r.json()
        assert et["slug"] == "test-demo-call" and et["length"] == 45
        eid = et["id"]
        # duplicate slug -> 409
        assert host_b.post(f"{API}/event-types", json={"title": "TEST Demo Call", "length": 45}).status_code == 409
        # update
        r = host_b.patch(f"{API}/event-types/{eid}", json={"description": "desc", "hidden": True, "before_buffer": 10,
                                                          "locations": [{"type": "link", "value": "https://meet.example.com/x"}]})
        assert r.status_code == 200
        g = host_b.get(f"{API}/event-types/{eid}").json()
        assert g["hidden"] is True and g["before_buffer"] == 10 and g["locations"][0]["type"] == "link"
        # invalid
        assert host_b.patch(f"{API}/event-types/{eid}", json={"length": 0}).status_code == 422
        # duplicate
        d = host_b.post(f"{API}/event-types/{eid}/duplicate", json={}).json()
        assert d["slug"] == "test-demo-call-copy" and d["id"] != eid and d["length"] == 45
        # delete both
        assert host_b.delete(f"{API}/event-types/{eid}").status_code == 200
        assert host_b.delete(f"{API}/event-types/{d['id']}").status_code == 200
        assert host_b.get(f"{API}/event-types/{eid}").status_code == 404

    def test_missing_title(self, host_b):
        assert host_b.post(f"{API}/event-types", json={"length": 30}).status_code == 400


# ---- schedules ----
class TestSchedules:
    def test_crud_and_default(self, host_b):
        scheds = host_b.get(f"{API}/schedules").json()
        default = next(s for s in scheds if s["is_default"])
        assert default["name"] == "Working Hours"
        assert host_b.delete(f"{API}/schedules/{default['id']}").status_code == 400
        s = host_b.post(f"{API}/schedules", json={"name": "TEST Sched"}).json()
        assert s["is_default"] if "is_default" in s else True
        av = s["availability"]
        av[1] = [{"start": "08:00", "end": "10:00"}, {"start": "13:00", "end": "15:00"}]
        r = host_b.patch(f"{API}/schedules/{s['id']}", json={"availability": av, "timezone": "Europe/London",
                                                             "date_overrides": [{"date": "2030-01-01", "ranges": []}]})
        assert r.status_code == 200, r.text
        g = host_b.get(f"{API}/schedules/{s['id']}").json()
        assert g["timezone"] == "Europe/London" and len(g["availability"][1]) == 2 and g["date_overrides"][0]["date"] == "2030-01-01"
        # invalid range
        bad = host_b.patch(f"{API}/schedules/{s['id']}", json={"availability": [[{"start": "10:00", "end": "09:00"}]] + [[]] * 6})
        assert bad.status_code == 422
        # set default then revert
        assert host_b.post(f"{API}/schedules/{s['id']}/default").status_code == 200
        assert host_b.get(f"{API}/schedules/{s['id']}").json()["is_default"] is True
        assert host_b.post(f"{API}/schedules/{default['id']}/default").status_code == 200
        assert host_b.delete(f"{API}/schedules/{s['id']}").status_code == 200
        assert host_b.get(f"{API}/schedules/{s['id']}").status_code == 404


# ---- public + slots ----
class TestPublic:
    def test_profile_hides_hidden(self):
        r = requests.get(f"{API}/public/users/testhost")
        assert r.status_code == 200
        slugs = [e["slug"] for e in r.json()["event_types"]]
        assert "secret" not in slugs and "30min" in slugs
        assert "email" not in r.json()["user"]

    def test_unknown_user_404(self):
        assert requests.get(f"{API}/public/users/nobody_zz_999").status_code == 404

    def test_slots_respect_notice(self):
        slots = get_slots("test_t1hostb", "30min")
        assert slots
        earliest = datetime.now(timezone.utc) + timedelta(minutes=120)
        assert all(datetime.fromisoformat(s.replace("Z", "+00:00")) >= earliest for s in slots)
        # host B is UTC Mon-Fri 9-17
        for s in slots:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
            assert d.weekday() < 5 and 9 <= d.hour < 17

    def test_bad_range(self):
        r = requests.get(f"{API}/public/slots", params={"username": "testhost", "slug": "30min",
                                                         "start": "2030-01-10T00:00:00Z", "end": "2030-01-01T00:00:00Z"})
        assert r.status_code == 400


# ---- bookings ----
class TestBookings:
    state = {}

    def test_book_and_double_book(self, host_b):
        slots = get_slots("test_t1hostb", "30min")
        start = slots[-1]
        r = book("30min", start)
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["status"] == "accepted" and b["start_time"] == start
        self.state["b1"] = b
        assert book("30min", start).status_code == 409
        # slot removed from listing
        assert start not in get_slots("test_t1hostb", "30min")
        # 15min overlapping same start also blocked
        assert start not in get_slots("test_t1hostb", "15min")
        pub = requests.get(f"{API}/public/bookings/{b['uid']}").json()
        assert pub["booking"]["status"] == "accepted"

    def test_unavailable_slot_409(self):
        # Saturday far future at 3am -> not in schedule
        assert book("30min", "2030-01-05T03:00:00Z").status_code == 409

    def test_buffer_respected(self, host_b):
        et = next(e for e in host_b.get(f"{API}/event-types").json() if e["slug"] == "15min")
        host_b.patch(f"{API}/event-types/{et['id']}", json={"after_buffer": 60})
        try:
            b1_start = datetime.fromisoformat(self.state["b1"]["start_time"].replace("Z", "+00:00"))
            slots = get_slots("test_t1hostb", "15min")
            # with 60-min after buffer, a 15min slot 30 min before b1 must be blocked
            blocked = iso(b1_start - timedelta(minutes=30))
            assert blocked not in slots
        finally:
            host_b.patch(f"{API}/event-types/{et['id']}", json={"after_buffer": 0})

    def test_list_and_host_cancel(self, host_b):
        b = self.state["b1"]
        up = host_b.get(f"{API}/bookings", params={"status": "upcoming"}).json()
        assert any(x["uid"] == b["uid"] for x in up)
        r = host_b.post(f"{API}/bookings/{b['id']}/cancel", json={"reason": "TEST reason"})
        assert r.status_code == 200 and r.json()["status"] == "cancelled"
        canc = host_b.get(f"{API}/bookings", params={"status": "cancelled"}).json()
        x = next(x for x in canc if x["uid"] == b["uid"])
        assert x["cancellation_reason"] == "TEST reason"
        assert host_b.post(f"{API}/bookings/{b['id']}/cancel", json={}).status_code == 400

    def test_requires_confirmation_flow(self, host_b):
        r = host_b.post(f"{API}/event-types", json={"title": "TEST Confirm Ev", "length": 30})
        et = r.json()
        try:
            host_b.patch(f"{API}/event-types/{et['id']}", json={"requires_confirmation": True})
            slots = get_slots("test_t1hostb", et["slug"])
            b1 = book(et["slug"], slots[-2]).json()
            b2 = book(et["slug"], slots[-3]).json()
            assert b1["status"] == "pending" and b2["status"] == "pending"
            unc = host_b.get(f"{API}/bookings", params={"status": "unconfirmed"}).json()
            assert {b1["uid"], b2["uid"]} <= {x["uid"] for x in unc}
            # pending blocks slot
            assert slots[-2] not in get_slots("test_t1hostb", et["slug"])
            c = host_b.post(f"{API}/bookings/{b1['id']}/confirm")
            assert c.status_code == 200 and c.json()["status"] == "accepted"
            rj = host_b.post(f"{API}/bookings/{b2['id']}/reject", json={"reason": "TEST no"})
            assert rj.status_code == 200 and rj.json()["status"] == "rejected"
            assert host_b.post(f"{API}/bookings/{b1['id']}/confirm").status_code == 400
            self.state["confirmed"] = b1
        finally:
            host_b.delete(f"{API}/event-types/{et['id']}")

    def test_attendee_cancel(self):
        b = self.state["confirmed"]
        r = requests.post(f"{API}/public/bookings/{b['uid']}/cancel", json={"reason": "TEST attendee"})
        assert r.status_code == 200 and r.json()["booking"]["status"] == "cancelled"

    def test_reschedule(self, host_b):
        slots = get_slots("test_t1hostb", "30min")
        old = book("30min", slots[-4]).json()
        assert old["status"] == "accepted"
        new_slots = get_slots("test_t1hostb", "30min")
        r = book("30min", new_slots[-5], reschedule_uid=old["uid"])
        assert r.status_code == 200, r.text
        new = r.json()
        assert new["from_reschedule"] == old["uid"]
        o = requests.get(f"{API}/public/bookings/{old['uid']}").json()["booking"]
        assert o["status"] == "cancelled" and o["rescheduled"] is True
        # rescheduling a cancelled booking fails
        assert book("30min", new_slots[-6], reschedule_uid=old["uid"]).status_code == 400
        host_b.post(f"{API}/bookings/{new['id']}/cancel", json={"reason": "TEST cleanup"})


# ---- webhooks ----
class TestWebhooks:
    def test_crud_ping(self, host_b):
        assert host_b.post(f"{API}/webhooks", json={"subscriber_url": "http://insecure.example.com"}).status_code == 422
        assert host_b.post(f"{API}/webhooks", json={"subscriber_url": "https://x.example.com", "event_triggers": ["NOPE"]}).status_code == 422
        w = host_b.post(f"{API}/webhooks", json={"subscriber_url": "https://httpbin.org/post", "secret": "s"}).json()
        assert w["active"] is True and len(w["event_triggers"]) == 5
        u = host_b.patch(f"{API}/webhooks/{w['id']}", json={"active": False}).json()
        assert u["active"] is False
        p = host_b.post(f"{API}/webhooks/{w['id']}/ping").json()
        assert "ok" in p and "status" in p
        assert host_b.delete(f"{API}/webhooks/{w['id']}").status_code == 200
        assert host_b.delete(f"{API}/webhooks/{w['id']}").status_code == 404


# ---- isolation ----
class TestIsolation:
    def test_cross_user(self, host_a, host_b):
        a_ets = host_a.get(f"{API}/event-types").json()
        a_sched = host_a.get(f"{API}/schedules").json()
        a_book = host_a.get(f"{API}/bookings", params={"status": "upcoming"}).json()
        assert a_ets and a_sched
        eid, sid = a_ets[0]["id"], a_sched[0]["id"]
        assert host_b.get(f"{API}/event-types/{eid}").status_code == 404
        assert host_b.patch(f"{API}/event-types/{eid}", json={"title": "hack"}).status_code == 404
        assert host_b.delete(f"{API}/event-types/{eid}").status_code == 404
        assert host_b.post(f"{API}/event-types/{eid}/duplicate", json={}).status_code == 404
        assert host_b.get(f"{API}/schedules/{sid}").status_code == 404
        assert host_b.patch(f"{API}/schedules/{sid}", json={"name": "hack"}).status_code == 404
        assert host_b.post(f"{API}/schedules/{sid}/default").status_code == 404
        assert host_b.delete(f"{API}/schedules/{sid}").status_code == 404
        # B cannot attach A's schedule to own event
        b_et = host_b.get(f"{API}/event-types").json()[0]
        assert host_b.patch(f"{API}/event-types/{b_et['id']}", json={"schedule_id": sid}).status_code == 404
        if a_book:
            bid = a_book[0]["id"]
            assert host_b.post(f"{API}/bookings/{bid}/cancel", json={}).status_code == 404
            assert host_b.post(f"{API}/bookings/{bid}/confirm").status_code == 404
        assert all(x["id"] != (a_book[0]["id"] if a_book else None) for x in host_b.get(f"{API}/bookings").json())
        # A's data intact
        assert host_a.get(f"{API}/event-types/{eid}").json()["title"] == a_ets[0]["title"]


# ---- date overrides affect public slots ----
class TestOverrides:
    def test_override_blocks_day(self, host_b):
        slots = get_slots("test_t1hostb", "30min")
        day = slots[len(slots) // 2][:10]
        sched = next(s for s in host_b.get(f"{API}/schedules").json() if s["is_default"])
        try:
            r = host_b.patch(f"{API}/schedules/{sched['id']}", json={"date_overrides": [{"date": day, "ranges": []}]})
            assert r.status_code == 200
            assert not [s for s in get_slots("test_t1hostb", "30min") if s.startswith(day)]
            host_b.patch(f"{API}/schedules/{sched['id']}", json={"date_overrides": [{"date": day, "ranges": [{"start": "10:00", "end": "11:00"}]}]})
            got = [s for s in get_slots("test_t1hostb", "30min") if s.startswith(day)]
            assert got == [f"{day}T10:00:00Z", f"{day}T10:30:00Z"]
        finally:
            host_b.patch(f"{API}/schedules/{sched['id']}", json={"date_overrides": []})
