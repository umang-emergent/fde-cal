import os
import subprocess
import sys
import pytest
import requests
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
HERE = os.path.dirname(__file__)


def clerk_token(email: str) -> str:
    out = subprocess.run([sys.executable, os.path.join(HERE, "clerk_token.py"), email, "token"],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def session_for(email: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json", "Authorization": f"Bearer {clerk_token(email)}"})
    return s


@pytest.fixture(scope="session")
def base_url():
    return BASE_URL


@pytest.fixture(scope="session")
def host_a():
    """Existing seeded host 'testhost' (read-only usage)."""
    return session_for("host+clerk_test@example.com")


@pytest.fixture(scope="session")
def host_b():
    """Fresh TEST host, onboarded via API."""
    s = session_for("t1hostb+clerk_test@example.com")
    me = s.get(f"{BASE_URL}/api/me").json()
    if not me.get("completed_onboarding"):
        avail = [[] if d in (0, 6) else [{"start": "09:00", "end": "17:00"}] for d in range(7)]
        r = s.post(f"{BASE_URL}/api/me/onboarding", json={"name": "TEST Host B", "username": "test_t1hostb",
                                                           "timezone": "UTC", "bio": "TEST bio", "availability": avail})
        assert r.status_code == 200, r.text
    return s
