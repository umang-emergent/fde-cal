# Google Calendar integration: configured state, connect URL, callback error redirect
import os
import subprocess
from urllib.parse import urlparse, parse_qs

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
CLIENT_ID = "262236140635-v2hhapttdb133qn5kp0ptda6cjo3vvc7.apps.googleusercontent.com"


@pytest.fixture(scope="module")
def client():
    tok = subprocess.check_output(["/root/.venv/bin/python", "tests/clerk_token.py", "host+clerk_test@example.com", "token"],
                                  cwd="/app/backend", text=True).strip().splitlines()[-1]
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {tok}"
    return s


def test_status_configured(client):
    r = client.get(f"{BASE_URL}/api/integrations/google/status")
    assert r.status_code == 200
    d = r.json()
    assert d["configured"] is True
    assert d["connected"] is False
    assert d["redirect_uri"] == f"{BASE_URL}/api/integrations/google/callback"


def test_connect_url(client):
    r = client.get(f"{BASE_URL}/api/integrations/google/connect")
    assert r.status_code == 200
    u = urlparse(r.json()["authorization_url"])
    assert u.netloc == "accounts.google.com"
    q = parse_qs(u.query)
    assert q["client_id"] == [CLIENT_ID]
    assert q["redirect_uri"][0].endswith("/api/integrations/google/callback")
    assert q["access_type"] == ["offline"]
    assert "https://www.googleapis.com/auth/calendar" in q["scope"][0]
    assert q["state"][0].count(".") == 2


def test_status_requires_auth():
    assert requests.get(f"{BASE_URL}/api/integrations/google/status").status_code in (401, 403)


@pytest.mark.parametrize("qs", ["", "?code=x&state=bad", "?code=x&state=u.1.deadbeef", "?error=access_denied"])
def test_callback_bad_state(qs):
    r = requests.get(f"{BASE_URL}/api/integrations/google/callback{qs}", allow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"].endswith("/apps?gcal=error")
