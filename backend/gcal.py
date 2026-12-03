import hashlib
import hmac
import logging
import os
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

logger = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
API = "https://www.googleapis.com/calendar/v3"
SCOPES = "https://www.googleapis.com/auth/calendar openid email"
CALLBACK_PATH = "/api/integrations/google/callback"


def configured() -> bool:
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def _sign(value: str) -> str:
    return hmac.new(os.environ["OAUTH_STATE_SECRET"].encode(), value.encode(), hashlib.sha256).hexdigest()


def _base(request: Request) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host", "")).split(",")[0].strip()
    scheme = "http" if host.startswith(("localhost", "127.")) else "https"
    return f"{scheme}://{host}"


class GoogleCalendar:
    def __init__(self, db):
        self.db = db

    async def _token(self, uid: str):
        cred = await self.db.credentials.find_one({"user_id": uid, "provider": "google", "invalid": {"$ne": True}}, {"_id": 0})
        if not cred or not configured():
            return None
        if cred["expires_at"] > time.time() + 60:
            return cred["access_token"]
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(TOKEN_URL, data={"client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                              "refresh_token": cred["refresh_token"], "grant_type": "refresh_token"})
        if r.status_code != 200:
            logger.warning("Google token refresh failed for %s: %s", uid, r.status_code)
            if r.status_code in (400, 401):
                await self.db.credentials.update_one({"user_id": uid, "provider": "google"}, {"$set": {"invalid": True}})
            return None
        j = r.json()
        await self.db.credentials.update_one({"user_id": uid, "provider": "google"}, {"$set": {
            "access_token": j["access_token"], "expires_at": time.time() + j.get("expires_in", 3600)}})
        return j["access_token"]

    async def busy(self, uid: str, start: datetime, end: datetime) -> list:
        token = await self._token(uid)
        if not token:
            return []
        body = {"timeMin": start.astimezone(timezone.utc).isoformat(), "timeMax": end.astimezone(timezone.utc).isoformat(), "items": [{"id": "primary"}]}
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post(f"{API}/freeBusy", json=body, headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            rows = r.json().get("calendars", {}).get("primary", {}).get("busy", [])
            parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
            return [(parse(b["start"]), parse(b["end"])) for b in rows]
        except Exception as exc:
            logger.warning("Google freeBusy failed for %s: %s", uid, exc)
            return []

    async def connected(self, uid: str) -> bool:
        return configured() and bool(await self.db.credentials.find_one({"user_id": uid, "provider": "google", "invalid": {"$ne": True}}, {"_id": 1}))

    async def create_event(self, uid: str, booking: dict, description: str, meet: bool = False, location: str = ""):
        """Returns {"id", "meet_url"} or None."""
        token = await self._token(uid)
        if not token:
            return None
        attendees = [{"email": booking["attendee"]["email"], "displayName": booking["attendee"]["name"]}] + [{"email": g} for g in booking.get("guests", [])]
        loc = booking.get("location") or {}
        body = {"summary": booking["title"], "description": description,
                "start": {"dateTime": booking["start_time"], "timeZone": "UTC"},
                "end": {"dateTime": booking["end_time"], "timeZone": "UTC"},
                "attendees": attendees, "location": location or loc.get("value") or loc.get("label") or ""}
        params = {"sendUpdates": "none"}
        if meet:
            body["conferenceData"] = {"createRequest": {"requestId": booking["uid"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
            body.pop("location")
            params["conferenceDataVersion"] = 1
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post(f"{API}/calendars/primary/events", params=params, json=body,
                                 headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            j = r.json()
            url = j.get("hangoutLink") or next((e["uri"] for e in (j.get("conferenceData") or {}).get("entryPoints", [])
                                                if e.get("entryPointType") == "video"), None)
            return {"id": j["id"], "meet_url": url}
        except Exception as exc:
            logger.warning("Google event create failed for %s: %s", uid, exc)
            return None

    async def delete_event(self, uid: str, event_id: str):
        token = await self._token(uid)
        if not token:
            return
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                await c.delete(f"{API}/calendars/primary/events/{event_id}", params={"sendUpdates": "none"},
                               headers={"Authorization": f"Bearer {token}"})
        except Exception as exc:
            logger.warning("Google event delete failed for %s: %s", uid, exc)


def make_router(db, current_user) -> APIRouter:
    r = APIRouter(prefix="/api/integrations/google")

    @r.get("/status")
    async def status(request: Request, user: dict = Depends(current_user)):
        cred = await db.credentials.find_one({"user_id": user["user_id"], "provider": "google"}, {"_id": 0, "email": 1, "invalid": 1})
        return {"configured": configured(), "connected": bool(cred and not cred.get("invalid")),
                "needs_reconnect": bool(cred and cred.get("invalid")), "email": cred.get("email") if cred else None,
                "redirect_uri": _base(request) + CALLBACK_PATH}

    @r.get("/connect")
    async def connect(request: Request, user: dict = Depends(current_user)):
        if not configured():
            raise HTTPException(503, "Google Calendar is not set up on this instance yet")
        payload = f"{user['user_id']}.{int(time.time())}"
        params = {"client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": _base(request) + CALLBACK_PATH,
                  "response_type": "code", "scope": SCOPES, "access_type": "offline", "prompt": "consent",
                  "state": f"{payload}.{_sign(payload)}"}
        return {"authorization_url": f"{AUTH_URL}?{urlencode(params)}"}

    @r.get("/callback")
    async def callback(request: Request, code: str = "", state: str = "", error: str = ""):
        base = _base(request)
        fail = RedirectResponse(f"{base}/apps?gcal=error")
        parts = state.rsplit(".", 2)
        if error or not code or len(parts) != 3 or not configured():
            return fail
        uid, ts, sig = parts
        if not hmac.compare_digest(sig, _sign(f"{uid}.{ts}")) or time.time() - int(ts) > 900:
            return fail
        async with httpx.AsyncClient(timeout=15) as c:
            t = await c.post(TOKEN_URL, data={"code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
                                              "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                              "redirect_uri": base + CALLBACK_PATH, "grant_type": "authorization_code"})
            if t.status_code != 200:
                logger.warning("Google token exchange failed: %s", t.text[:200])
                return fail
            tok = t.json()
            info = await c.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok['access_token']}"})
        old = await db.credentials.find_one({"user_id": uid, "provider": "google"}, {"_id": 0, "refresh_token": 1})
        refresh = tok.get("refresh_token") or (old or {}).get("refresh_token")
        if not refresh:
            return fail
        await db.credentials.update_one({"user_id": uid, "provider": "google"}, {"$set": {
            "access_token": tok["access_token"], "refresh_token": refresh, "expires_at": time.time() + tok.get("expires_in", 3600),
            "email": info.json().get("email") if info.status_code == 200 else None, "invalid": False,
            "created_at": datetime.now(timezone.utc).isoformat()}}, upsert=True)
        return RedirectResponse(f"{base}/apps?gcal=connected")

    @r.delete("/disconnect")
    async def disconnect(user: dict = Depends(current_user)):
        await db.credentials.delete_one({"user_id": user["user_id"], "provider": "google"})
        return {"ok": True}

    return r
