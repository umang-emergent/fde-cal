import subprocess, httpx, sys
from datetime import datetime, timedelta, timezone

A = "http://localhost:8001/api"


def tok(email):
    return subprocess.check_output(["/root/.venv/bin/python", "/app/backend/tests/clerk_token.py", email, "token"], cwd="/app/backend").decode().strip()


def client(email):
    return httpx.Client(base_url=A, headers={"Authorization": f"Bearer {tok(email)}"}, timeout=30)


AV = [[], *[[{"start": "00:00", "end": "23:59"}]] * 5, []]
AV = [[{"start": "00:00", "end": "23:59"}]] * 7


def onboard(c, username):
    me = c.get("/me").json()
    if not me["completed_onboarding"]:
        r = c.post("/me/onboarding", json={"name": username.title(), "username": username, "timezone": "UTC", "availability": AV})
        assert r.status_code == 200, r.text
    return c.get("/me").json()


h = client("host+clerk_test@example.com"); onboard(h, "testhost")
b = client("smokeb+clerk_test@example.com"); onboard(b, "smokeb")
ets = {e["slug"]: e for e in h.get("/event-types").json()}
et = ets["15min"]
r = h.patch(f"/event-types/{et['id']}", json={"booking_fields": [
    {"id": "company", "label": "Company", "type": "text", "required": True},
    {"id": "size", "label": "Team size", "type": "select", "required": False, "options": ["1-10", "11-50"]},
    {"id": "agree", "label": "I agree", "type": "checkbox", "required": True}],
    "recurring": {"enabled": True, "freq": "weekly", "max_count": 3}, "minimum_notice": 0})
assert r.status_code == 200, r.text
now = datetime.now(timezone.utc)
s = (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"); e = (now + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
slots = httpx.get(f"{A}/public/slots", params={"username": "testhost", "slug": "15min", "start": s, "end": e}).json()["slots"]
pub = lambda body: httpx.post(f"{A}/public/bookings", json={"username": "testhost", "slug": "15min", "name": "Rec", "email": "delivered@resend.dev", "timezone": "UTC", **body})
r = pub({"start": slots[5], "responses": {"company": "Acme"}}); print("missing checkbox ->", r.status_code, r.json().get("detail"))
r = pub({"start": slots[5], "responses": {"company": "Acme", "agree": True, "size": "1-10"}, "recurring_count": 3}); print("recurring ->", r.status_code)
bk = r.json(); print(bk["recurring_count"], bk["responses"])
pb = httpx.get(f"{A}/public/bookings/{bk['uid']}").json(); print("series", len(pb["series"]))
r = httpx.post(f"{A}/public/bookings/{bk['uid']}/cancel", json={"all_remaining": False}); print("cancel one", r.status_code, [x["status"] for x in r.json()["series"]])
r = httpx.post(f"{A}/public/bookings/{pb['series'][1]['uid']}/cancel", json={"all_remaining": True}); print("cancel rest", [x["status"] for x in r.json()["series"]])
# teams
t = h.post("/teams", json={"name": "Smoke Team", "slug": "smoke-team-x"})
tid = t.json()["id"] if t.status_code == 200 else [x for x in h.get("/teams").json()["teams"] if x["slug"] == "smoke-team-x"][0]["id"]
h.post(f"/teams/{tid}/invite", json={"email": "smokeb+clerk_test@example.com"})
print("invites for b", b.get("/teams").json()["invites"])
print("accept", b.post(f"/teams/{tid}/accept").status_code)
for st in ("round_robin", "collective"):
    r = h.post(f"/teams/{tid}/event-types", json={"title": f"Team {st}", "slug": f"t-{st.replace('_', '-')}", "length": 30, "scheduling_type": st})
    print("team et", st, r.status_code)
for st in ("round_robin", "collective"):
    sl = httpx.get(f"{A}/public/slots", params={"team": "smoke-team-x", "slug": f"t-{st.replace('_', '-')}", "start": s, "end": e}).json()["slots"]
    hosts = []
    for i in (40, 41, 42):
        r = httpx.post(f"{A}/public/bookings", json={"team": "smoke-team-x", "slug": f"t-{st.replace('_', '-')}", "start": sl[i], "name": "T", "email": "delivered@resend.dev", "timezone": "UTC"})
        hosts.append(r.json().get("host_ids"))
    print(st, hosts)
print("b sees team booking:", len(b.get("/bookings?status=upcoming").json()))
print("cron 401:", httpx.post(f"{A}/cron/workflows").status_code)
