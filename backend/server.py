import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
import uuid
from collections import defaultdict
from contextlib import suppress
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

import httpx
import requests
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr, Field, field_validator
import ipaddress
import socket
from urllib.parse import urlparse
from pymongo import ASCENDING, IndexModel
from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

try:
    from backend.clerk_auth import clerk_router, require_user
    from backend import emails, gcal
    from backend.outbox import EmailOutbox
except ModuleNotFoundError:
    from clerk_auth import clerk_router, require_user
    import emails
    import gcal
    from outbox import EmailOutbox

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]
logger = logging.getLogger(__name__)
gcal_client = gcal.GoogleCalendar(db)
outbox = EmailOutbox(db)

INDEXES: dict[str, list[IndexModel]] = {
    "users": [
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True),
        IndexModel([("username", ASCENDING)], name="username", unique=True,
                   partialFilterExpression={"username": {"$type": "string"}}),
    ],
    "event_types": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("slug", ASCENDING)], name="user_slug", unique=True),
    ],
    "schedules": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING)], name="user_id"),
    ],
    "bookings": [
        IndexModel([("uid", ASCENDING)], name="uid", unique=True),
        IndexModel([("user_id", ASCENDING), ("start_time", ASCENDING)], name="user_start"),
        IndexModel([("user_id", ASCENDING), ("status", ASCENDING)], name="user_status"),
        IndexModel([("host_ids", ASCENDING), ("start_time", ASCENDING)], name="hosts_start"),
        IndexModel([("recurring_id", ASCENDING)], name="recurring_id"),
        IndexModel([("event_type_id", ASCENDING), ("status", ASCENDING)], name="et_status"),
        IndexModel([("user_id", ASCENDING), ("start_time", ASCENDING)], name="active_slot", unique=True,
                   partialFilterExpression={"active_slot": True}),
    ],
    "teams": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("slug", ASCENDING)], name="slug", unique=True),
        IndexModel([("members.user_id", ASCENDING)], name="member_user"),
        IndexModel([("members.email", ASCENDING)], name="member_email"),
    ],
    "credentials": [IndexModel([("user_id", ASCENDING), ("provider", ASCENDING)], name="user_provider", unique=True)],
    "email_outbox": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("status", ASCENDING), ("next_attempt_at", ASCENDING)], name="status_next"),
        IndexModel([("booking_uid", ASCENDING)], name="booking_uid"),
    ],
    "webhooks": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING)], name="user_id"),
    ],
}


async def ensure_indexes() -> None:
    with suppress(Exception):
        await db.bookings.update_many({"status": {"$in": ["accepted", "pending"]}, "active_slot": {"$exists": False}},
                                      {"$set": {"active_slot": True}})
        await db.event_types.update_many({"workflows": {"$exists": False}}, {"$set": {
            "workflows": default_workflows(), "booking_fields": [], "team_id": None, "scheduling_type": None, "host_ids": [],
            "recurring": {"enabled": False, "freq": "weekly", "max_count": 4}}})
        async for b in db.bookings.find({"host_ids": {"$exists": False}}, {"_id": 0, "uid": 1, "user_id": 1}):
            await db.bookings.update_one({"uid": b["uid"]}, {"$set": {"host_ids": [b["user_id"]]}})
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)

app = FastAPI()
api_router = APIRouter(prefix="/api")

# ---------- helpers ----------
HM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,29}$")
RESERVED = {"api", "event-types", "bookings", "availability", "apps", "settings", "onboarding",
            "sign-in", "sign-up", "booking", "reschedule", "auth", "admin", "static", "favicon.ico"}
TRIGGERS = ["BOOKING_CREATED", "BOOKING_REQUESTED", "BOOKING_RESCHEDULED", "BOOKING_CANCELLED", "BOOKING_REJECTED"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "Invalid datetime")
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def slugify(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", s.lower().strip())).strip("-")[:60]


def check_tz(tz: str) -> str:
    try:
        ZoneInfo(tz)
    except Exception:
        raise ValueError("Invalid timezone")
    return tz


def default_availability() -> list:
    return [[] if d in (0, 6) else [{"start": "09:00", "end": "17:00"}] for d in range(7)]


def public_host_url(url: str) -> bool:
    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, 443)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def app_base(request: Request) -> Optional[str]:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host", "")).split(",")[0].strip()
    if not host or host.startswith(("localhost", "127.", "0.0.0.0")):
        return None
    return f"https://{host}"


# ---------- models ----------
class Range(BaseModel):
    start: str
    end: str

    @field_validator("start", "end")
    @classmethod
    def _hm(cls, v):
        if not HM_RE.match(v):
            raise ValueError("Time must be HH:MM")
        return v


def _check_ranges(ranges: list) -> list:
    for r in ranges:
        if r.start >= r.end:
            raise ValueError("End time must be after start time")
    return ranges


class DateOverride(BaseModel):
    date: str
    ranges: List[Range] = []

    @field_validator("date")
    @classmethod
    def _d(cls, v):
        date.fromisoformat(v)
        return v

    @field_validator("ranges")
    @classmethod
    def _r(cls, v):
        return _check_ranges(v)


class ScheduleIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    timezone: Optional[str] = None
    availability: Optional[List[List[Range]]] = None
    date_overrides: Optional[List[DateOverride]] = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        return v if v is None else check_tz(v)

    @field_validator("availability")
    @classmethod
    def _av(cls, v):
        if v is not None:
            if len(v) != 7:
                raise ValueError("availability needs 7 days")
            for day in v:
                _check_ranges(day)
        return v


class Location(BaseModel):
    type: str = Field(pattern="^(in_person|link|phone|attendee_phone|attendee_in_person|google_meet)$")
    value: str = Field("", max_length=500)


class BookingField(BaseModel):
    id: str = Field(pattern="^[a-z0-9_-]{1,40}$")
    label: str = Field(min_length=1, max_length=200)
    type: str = Field(pattern="^(text|textarea|phone|select|checkbox)$")
    required: bool = False
    options: List[str] = Field(default_factory=list, max_length=30)


class Recurring(BaseModel):
    enabled: bool = False
    freq: str = Field("weekly", pattern="^(weekly|biweekly|monthly)$")
    max_count: int = Field(4, ge=2, le=24)


class WorkflowStep(BaseModel):
    trigger: str = Field(pattern="^(before_24h|before_1h|after_end)$")
    enabled: bool = False
    subject: str = Field("", max_length=200)
    body: str = Field("", max_length=3000)


class EventTypeIn(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    slug: Optional[str] = Field(None, max_length=60)
    description: Optional[str] = Field(None, max_length=5000)
    length: Optional[int] = Field(None, ge=1, le=1440)
    locations: Optional[List[Location]] = None
    hidden: Optional[bool] = None
    requires_confirmation: Optional[bool] = None
    before_buffer: Optional[int] = Field(None, ge=0, le=720)
    after_buffer: Optional[int] = Field(None, ge=0, le=720)
    minimum_notice: Optional[int] = Field(None, ge=0, le=525600)
    slot_interval: Optional[int] = Field(None, ge=0, le=1440)
    period_days: Optional[int] = Field(None, ge=0, le=3650)
    schedule_id: Optional[str] = None
    disable_guests: Optional[bool] = None
    booking_fields: Optional[List[BookingField]] = Field(None, max_length=20)
    recurring: Optional[Recurring] = None
    workflows: Optional[List[WorkflowStep]] = Field(None, max_length=3)
    scheduling_type: Optional[str] = Field(None, pattern="^(round_robin|collective)$")
    host_ids: Optional[List[str]] = None


class ProfileIn(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    username: Optional[str] = None
    bio: Optional[str] = Field(None, max_length=1000)
    timezone: Optional[str] = None
    time_format: Optional[int] = Field(None, ge=12, le=24)
    week_start: Optional[str] = Field(None, pattern="^(Sunday|Monday|Saturday)$")
    brand_color: Optional[str] = Field(None, pattern="^#[0-9a-fA-F]{6}$")
    dark_brand_color: Optional[str] = Field(None, pattern="^#[0-9a-fA-F]{6}$")
    theme: Optional[str] = Field(None, pattern="^(system|light|dark)$")

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        return v if v is None else check_tz(v)


class OnboardingIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    username: str
    timezone: str
    bio: str = Field("", max_length=1000)
    availability: List[List[Range]]

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        return check_tz(v)


class BookingIn(BaseModel):
    username: Optional[str] = None
    team: Optional[str] = None
    responses: dict = Field(default_factory=dict)
    recurring_count: int = Field(1, ge=1, le=24)
    slug: str
    start: str
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    notes: str = Field("", max_length=5000)
    timezone: str
    location_index: int = 0
    location_value: str = Field("", max_length=500)
    guests: List[EmailStr] = Field(default_factory=list, max_length=10)
    reschedule_uid: Optional[str] = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        return check_tz(v)


class ReasonIn(BaseModel):
    reason: str = Field("", max_length=1000)
    all_remaining: bool = False


class WebhookIn(BaseModel):
    subscriber_url: Optional[str] = Field(None, max_length=1000)
    event_triggers: Optional[List[str]] = None
    active: Optional[bool] = None
    secret: Optional[str] = Field(None, max_length=200)

    @field_validator("subscriber_url")
    @classmethod
    def _url(cls, v):
        if v is not None and (not re.match(r"^https://[^\s/$.?#].[^\s]*$", v) or not public_host_url(v)):
            raise ValueError("Subscriber URL must be a public https:// address")
        return v

    @field_validator("event_triggers")
    @classmethod
    def _tr(cls, v):
        if v is not None and any(t not in TRIGGERS for t in v):
            raise ValueError("Unknown trigger")
        return v


# ---------- auth / users ----------
def clerk_profile(uid: str) -> tuple[str, str, str]:
    r = requests.get(f"https://api.clerk.com/v1/users/{uid}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "emergent-app"})
    r.raise_for_status()
    j = r.json()
    addrs = j.get("email_addresses") or []
    primary = next((e["email_address"] for e in addrs if e["id"] == j.get("primary_email_address_id")),
                   addrs[0]["email_address"] if addrs else "")
    name = " ".join(filter(None, [j.get("first_name"), j.get("last_name")]))
    return primary, name, j.get("image_url") or ""


async def current_user(auth: dict = Depends(require_user)) -> dict:
    uid = auth["user_id"]
    u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if u is None:
        email, name, avatar = await run_in_threadpool(clerk_profile, uid)
        doc = {"user_id": uid, "email": email, "name": name, "avatar_url": avatar, "username": None, "bio": "",
               "timezone": "UTC", "time_format": 12, "week_start": "Sunday", "brand_color": "#292929",
               "dark_brand_color": "#fafafa", "theme": "system", "default_schedule_id": None,
               "completed_onboarding": False, "created_at": iso(now_utc())}
        await db.users.update_one({"user_id": uid}, {"$setOnInsert": doc}, upsert=True)
        u = await db.users.find_one({"user_id": uid}, {"_id": 0})
    return u


async def validate_username(username: str, uid: str) -> str:
    username = username.strip().lower()
    if not USERNAME_RE.match(username) or username in RESERVED:
        raise HTTPException(400, "Username must be 2-30 characters: letters, numbers, dots, dashes or underscores")
    if await db.users.find_one({"username": username, "user_id": {"$ne": uid}}):
        raise HTTPException(409, "Username is already taken")
    return username


@api_router.get("/")
async def root():
    return {"message": "Cal.diy API"}


@api_router.get("/me")
async def get_me(user: dict = Depends(current_user)):
    return user


@api_router.patch("/me")
async def update_me(body: ProfileIn, user: dict = Depends(current_user)):
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "username" in data:
        data["username"] = await validate_username(data["username"], user["user_id"])
    if data:
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": data})
    return await db.users.find_one({"user_id": user["user_id"]}, {"_id": 0})


@api_router.get("/username-available")
async def username_available(username: str, user: dict = Depends(current_user)):
    try:
        await validate_username(username, user["user_id"])
        return {"available": True}
    except HTTPException as e:
        return {"available": False, "message": e.detail}


@api_router.post("/me/onboarding")
async def complete_onboarding(body: OnboardingIn, user: dict = Depends(current_user)):
    uid = user["user_id"]
    username = await validate_username(body.username, uid)
    for day in body.availability:
        _check_ranges(day)
    if len(body.availability) != 7:
        raise HTTPException(400, "availability needs 7 days")
    sched_id = user.get("default_schedule_id")
    if not sched_id:
        sched_id = str(uuid.uuid4())
        await db.schedules.insert_one({"id": sched_id, "user_id": uid, "name": "Working Hours", "timezone": body.timezone,
                                       "availability": [[r.model_dump() for r in d] for d in body.availability],
                                       "date_overrides": [], "created_at": iso(now_utc())})
    if not await db.event_types.count_documents({"user_id": uid}):
        for i, (title, slug, length, hidden) in enumerate([("15 Min Meeting", "15min", 15, False),
                                                           ("30 Min Meeting", "30min", 30, False),
                                                           ("Secret Meeting", "secret", 15, True)]):
            await db.event_types.insert_one(new_event_type(uid, title, slug, length, "", hidden=hidden, position=i))
    await db.users.update_one({"user_id": uid}, {"$set": {
        "name": body.name, "username": username, "timezone": body.timezone, "bio": body.bio,
        "default_schedule_id": sched_id, "completed_onboarding": True}})
    return await db.users.find_one({"user_id": uid}, {"_id": 0})


# ---------- event types ----------
def new_event_type(uid, title, slug, length, description, hidden=False, position=0) -> dict:
    return {"id": str(uuid.uuid4()), "user_id": uid, "title": title, "slug": slug, "description": description,
            "length": length, "locations": [], "hidden": hidden, "requires_confirmation": False,
            "before_buffer": 0, "after_buffer": 0, "minimum_notice": 120, "slot_interval": 0, "period_days": 0,
            "schedule_id": None, "disable_guests": False, "position": position, "created_at": iso(now_utc()),
            "booking_fields": [], "recurring": {"enabled": False, "freq": "weekly", "max_count": 4},
            "workflows": default_workflows(), "team_id": None, "scheduling_type": None, "host_ids": []}


def default_workflows() -> list:
    return [
        {"trigger": "before_24h", "enabled": False, "subject": "Reminder: {EVENT_NAME} tomorrow",
         "body": "Hi {ATTENDEE_NAME},\n\nThis is a reminder about your upcoming event {EVENT_NAME} with {ORGANIZER_NAME} on {EVENT_DATE} at {EVENT_TIME} ({TIMEZONE})."},
        {"trigger": "before_1h", "enabled": False, "subject": "Starting soon: {EVENT_NAME}",
         "body": "Hi {ATTENDEE_NAME},\n\n{EVENT_NAME} with {ORGANIZER_NAME} starts in about an hour, at {EVENT_TIME} ({TIMEZONE}).\nLocation: {LOCATION}"},
        {"trigger": "after_end", "enabled": False, "subject": "Thanks for meeting with {ORGANIZER_NAME}",
         "body": "Hi {ATTENDEE_NAME},\n\nThanks for attending {EVENT_NAME}. We hope it was useful!"},
    ]


async def unique_slug(uid: str, slug: str, exclude_id: Optional[str] = None) -> str:
    slug = slugify(slug)
    if not slug:
        raise HTTPException(400, "URL slug is required")
    q = {"user_id": uid, "slug": slug}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    if await db.event_types.find_one(q):
        raise HTTPException(409, "You already have an event type with this URL")
    return slug


async def et_scope(user: dict) -> dict:
    return {"$or": [{"user_id": user["user_id"], "team_id": None}, {"team_id": {"$in": await admin_team_ids(user["user_id"])}}]}


@api_router.get("/event-types")
async def list_event_types(user: dict = Depends(current_user)):
    return await db.event_types.find({"user_id": user["user_id"], "team_id": None}, {"_id": 0}).sort([("position", 1), ("created_at", 1)]).to_list(500)


@api_router.post("/event-types")
async def create_event_type(body: EventTypeIn, user: dict = Depends(current_user)):
    if not body.title or not body.length:
        raise HTTPException(400, "Title and duration are required")
    slug = await unique_slug(user["user_id"], body.slug or body.title)
    count = await db.event_types.count_documents({"user_id": user["user_id"]})
    doc = new_event_type(user["user_id"], body.title, slug, body.length, body.description or "", position=count)
    await db.event_types.insert_one(doc)
    doc.pop("_id", None)
    return doc


@api_router.get("/event-types/{eid}")
async def get_event_type(eid: str, user: dict = Depends(current_user)):
    et = await db.event_types.find_one({"id": eid, **(await et_scope(user))}, {"_id": 0})
    if not et:
        raise HTTPException(404, "Event type not found")
    return et


@api_router.patch("/event-types/{eid}")
async def update_event_type(eid: str, body: EventTypeIn, user: dict = Depends(current_user)):
    et = await get_event_type(eid, user)
    data = body.model_dump(exclude_unset=True)
    if not et.get("team_id"):
        data.pop("scheduling_type", None)
        data.pop("host_ids", None)
    elif data.get("host_ids") is not None:
        team = await db.teams.find_one({"id": et["team_id"]}, {"_id": 0})
        ids = {m["user_id"] for m in team["members"] if m.get("accepted")}
        data["host_ids"] = [h for h in data["host_ids"] if h in ids]
    if any(l["type"] == "google_meet" for l in data.get("locations") or []) and \
            not any(l["type"] == "google_meet" for l in et.get("locations") or []) and not await gcal_client.connected(user["user_id"]):
        raise HTTPException(400, "Connect Google Calendar on the Apps page to use Google Meet")
    for f in data.get("booking_fields") or []:
        if f["type"] == "select" and not f["options"]:
            raise HTTPException(400, f"Add at least one option for '{f['label']}'")
    for k in ("title", "length", "slug"):
        if k in data and data[k] is None:
            data.pop(k)
    if "slug" in data:
        data["slug"] = await unique_slug(et["user_id"], data["slug"], eid)
    if data.get("schedule_id") and not et.get("team_id") and not await db.schedules.find_one({"id": data["schedule_id"], "user_id": user["user_id"]}):
        raise HTTPException(404, "Schedule not found")
    if data:
        await db.event_types.update_one({"id": eid}, {"$set": data})
    return await get_event_type(eid, user)


@api_router.post("/event-types/{eid}/duplicate")
async def duplicate_event_type(eid: str, body: EventTypeIn, user: dict = Depends(current_user)):
    src = await get_event_type(eid, user)
    slug = await unique_slug(src["user_id"], body.slug or f"{src['slug']}-copy")
    doc = {**src, "id": str(uuid.uuid4()), "slug": slug, "title": body.title or f"{src['title']} (copy)",
           "position": await db.event_types.count_documents({"user_id": user["user_id"]}), "created_at": iso(now_utc())}
    if body.length:
        doc["length"] = body.length
    if body.description is not None:
        doc["description"] = body.description
    await db.event_types.insert_one(doc)
    doc.pop("_id", None)
    return doc


@api_router.delete("/event-types/{eid}")
async def delete_event_type(eid: str, user: dict = Depends(current_user)):
    await get_event_type(eid, user)
    r = await db.event_types.delete_one({"id": eid, **(await et_scope(user))})
    if not r.deleted_count:
        raise HTTPException(404, "Event type not found")
    return {"ok": True}


# ---------- schedules ----------
@api_router.get("/schedules")
async def list_schedules(user: dict = Depends(current_user)):
    items = await db.schedules.find({"user_id": user["user_id"]}, {"_id": 0}).sort("created_at", 1).to_list(200)
    for s in items:
        s["is_default"] = s["id"] == user.get("default_schedule_id")
    return items


@api_router.post("/schedules")
async def create_schedule(body: ScheduleIn, user: dict = Depends(current_user)):
    doc = {"id": str(uuid.uuid4()), "user_id": user["user_id"], "name": body.name or "New Schedule",
           "timezone": body.timezone or user.get("timezone") or "UTC",
           "availability": [[r.model_dump() for r in d] for d in body.availability] if body.availability else default_availability(),
           "date_overrides": [], "created_at": iso(now_utc())}
    await db.schedules.insert_one(doc)
    doc.pop("_id", None)
    if not user.get("default_schedule_id"):
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"default_schedule_id": doc["id"]}})
    return doc


@api_router.get("/schedules/{sid}")
async def get_schedule(sid: str, user: dict = Depends(current_user)):
    s = await db.schedules.find_one({"id": sid, "user_id": user["user_id"]}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Schedule not found")
    s["is_default"] = s["id"] == user.get("default_schedule_id")
    return s


@api_router.patch("/schedules/{sid}")
async def update_schedule(sid: str, body: ScheduleIn, user: dict = Depends(current_user)):
    await get_schedule(sid, user)
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if data:
        await db.schedules.update_one({"id": sid, "user_id": user["user_id"]}, {"$set": data})
    return await get_schedule(sid, user)


@api_router.post("/schedules/{sid}/default")
async def set_default_schedule(sid: str, user: dict = Depends(current_user)):
    await get_schedule(sid, user)
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"default_schedule_id": sid}})
    return {"ok": True}


@api_router.delete("/schedules/{sid}")
async def delete_schedule(sid: str, user: dict = Depends(current_user)):
    if sid == user.get("default_schedule_id"):
        raise HTTPException(400, "You can't delete your default schedule. Set another schedule as default first.")
    r = await db.schedules.delete_one({"id": sid, "user_id": user["user_id"]})
    if not r.deleted_count:
        raise HTTPException(404, "Schedule not found")
    await db.event_types.update_many({"user_id": user["user_id"], "schedule_id": sid}, {"$set": {"schedule_id": None}})
    return {"ok": True}


# ---------- slots ----------
def _hm(s: str) -> timedelta:
    h, m = s.split(":")
    return timedelta(hours=int(h), minutes=int(m))


def day_ranges(schedule: dict, d: date) -> list:
    ds = d.isoformat()
    for o in schedule.get("date_overrides", []):
        if o["date"] == ds:
            return o["ranges"]
    return schedule["availability"][(d.weekday() + 1) % 7]


def compute_slots(event: dict, schedule: dict, busy: list, start: datetime, end: datetime) -> list:
    tz = ZoneInfo(schedule["timezone"])
    length = timedelta(minutes=event["length"])
    step = timedelta(minutes=event.get("slot_interval") or event["length"])
    now = now_utc()
    earliest = now + timedelta(minutes=event.get("minimum_notice") or 0)
    latest = now + timedelta(days=event["period_days"]) if event.get("period_days") else None
    before = timedelta(minutes=event.get("before_buffer") or 0)
    after = timedelta(minutes=event.get("after_buffer") or 0)
    d = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date() + timedelta(days=1)
    out = set()
    while d <= last:
        midnight = datetime(d.year, d.month, d.day, tzinfo=tz)
        for r in day_ranges(schedule, d):
            t = midnight + _hm(r["start"])
            r_end = midnight + _hm(r["end"])
            while t + length <= r_end:
                tu = t.astimezone(timezone.utc)
                if start <= tu < end and tu >= earliest and (latest is None or tu <= latest):
                    s0, s1 = tu - before, tu + length + after
                    if not any(s0 < b1 and b0 < s1 for b0, b1 in busy):
                        out.add(iso(tu))
                t += step
        d += timedelta(days=1)
    return sorted(out)


async def user_schedule(u: dict, et: Optional[dict] = None) -> dict:
    sched = None
    if et and et.get("schedule_id") and not et.get("team_id"):
        sched = await db.schedules.find_one({"id": et["schedule_id"], "user_id": u["user_id"]}, {"_id": 0})
    if not sched and u.get("default_schedule_id"):
        sched = await db.schedules.find_one({"id": u["default_schedule_id"], "user_id": u["user_id"]}, {"_id": 0})
    return sched or {"timezone": u.get("timezone") or "UTC", "availability": default_availability(), "date_overrides": []}


def team_display(team: dict, owner: dict) -> dict:
    return {"name": team["name"], "username": None, "team_slug": team["slug"], "bio": team.get("bio", ""), "avatar_url": None,
            "brand_color": owner.get("brand_color", "#292929"), "dark_brand_color": owner.get("dark_brand_color", "#fafafa"),
            "theme": owner.get("theme", "system"), "week_start": owner.get("week_start", "Sunday"),
            "time_format": owner.get("time_format", 12), "timezone": owner.get("timezone", "UTC")}


async def team_hosts(team: dict, et: dict) -> list:
    member_ids = [m["user_id"] for m in team["members"] if m.get("accepted") and m.get("user_id")]
    ids = [h for h in (et.get("host_ids") or member_ids) if h in member_ids]
    return await db.users.find({"user_id": {"$in": ids}, "completed_onboarding": True}, {"_id": 0}).to_list(100)


async def resolve_event(username: Optional[str], team_slug: Optional[str], slug: str):
    """Returns (display, event_type, [(host_user, schedule)], team)."""
    if team_slug:
        team = await db.teams.find_one({"slug": team_slug.lower()}, {"_id": 0})
        if not team:
            raise HTTPException(404, "Team not found")
        et = await db.event_types.find_one({"team_id": team["id"], "slug": slug}, {"_id": 0})
        if not et:
            raise HTTPException(404, "Event type not found")
        owner = await db.users.find_one({"user_id": team["owner_id"]}, {"_id": 0}) or {}
        hosts = [(u, await user_schedule(u)) for u in await team_hosts(team, et)]
        return team_display(team, owner), et, hosts, team
    host = await db.users.find_one({"username": (username or "").lower(), "completed_onboarding": True}, {"_id": 0})
    if not host:
        raise HTTPException(404, "User not found")
    et = await db.event_types.find_one({"user_id": host["user_id"], "slug": slug, "team_id": None}, {"_id": 0})
    if not et:
        raise HTTPException(404, "Event type not found")
    return public_host(host), et, [(host, await user_schedule(host, et))], None


async def busy_times(host_id: str, start: datetime, end: datetime, exclude_uid: Optional[str] = None) -> list:
    q = {"host_ids": host_id, "status": {"$in": ["accepted", "pending"]},
         "start_time": {"$lt": iso(end + timedelta(days=1))}, "end_time": {"$gt": iso(start - timedelta(days=1))}}
    if exclude_uid:
        q["uid"] = {"$ne": exclude_uid}
    rows = await db.bookings.find(q, {"_id": 0, "start_time": 1, "end_time": 1}).to_list(5000)
    busy = [(parse_iso(b["start_time"]), parse_iso(b["end_time"])) for b in rows]
    if exclude_uid:
        old = await db.bookings.find_one({"uid": exclude_uid}, {"_id": 0, "start_time": 1, "end_time": 1})
        ext = await gcal_client.busy(host_id, start - timedelta(days=1), end + timedelta(days=1))
        if old:  # the booking being moved is on Google too; don't let it block itself
            o = (parse_iso(old["start_time"]), parse_iso(old["end_time"]))
            ext = [b for b in ext if b != o]
        return busy + ext
    return busy + await gcal_client.busy(host_id, start - timedelta(days=1), end + timedelta(days=1))


async def available_map(et: dict, hosts: list, s: datetime, e: datetime, exclude_uid: Optional[str] = None) -> dict:
    per: dict = {}
    for u, sched in hosts:
        busy = await busy_times(u["user_id"], s, e, exclude_uid)
        for slot in compute_slots(et, sched, busy, s, e):
            per.setdefault(slot, []).append(u["user_id"])
    if et.get("scheduling_type") == "collective":
        per = {k: v for k, v in per.items() if len(v) == len(hosts)}
    return per


def public_host(u: dict) -> dict:
    return {k: u.get(k) for k in ("name", "username", "bio", "avatar_url", "brand_color", "dark_brand_color",
                                   "theme", "week_start", "time_format", "timezone")}


def public_event(et: dict) -> dict:
    return {k: et.get(k) for k in ("id", "title", "slug", "description", "length", "locations", "hidden",
                                    "requires_confirmation", "disable_guests", "period_days", "booking_fields",
                                    "recurring", "scheduling_type", "team_id")}


@api_router.get("/public/users/{username}")
async def public_profile(username: str):
    host = await db.users.find_one({"username": username.lower(), "completed_onboarding": True}, {"_id": 0})
    if not host:
        raise HTTPException(404, "User not found")
    ets = await db.event_types.find({"user_id": host["user_id"], "hidden": False, "team_id": None}, {"_id": 0}).sort([("position", 1), ("created_at", 1)]).to_list(200)
    return {"user": public_host(host), "event_types": [public_event(e) for e in ets]}


@api_router.get("/public/users/{username}/event-types/{slug}")
async def public_event_type(username: str, slug: str):
    display, et, hosts, _ = await resolve_event(username, None, slug)
    return {"user": display, "event_type": public_event(et), "schedule_timezone": hosts[0][1]["timezone"]}


@api_router.get("/public/teams/{team_slug}")
async def public_team(team_slug: str):
    team = await db.teams.find_one({"slug": team_slug.lower()}, {"_id": 0})
    if not team:
        raise HTTPException(404, "Team not found")
    owner = await db.users.find_one({"user_id": team["owner_id"]}, {"_id": 0}) or {}
    ets = await db.event_types.find({"team_id": team["id"], "hidden": False}, {"_id": 0}).sort("created_at", 1).to_list(200)
    members = await db.users.find({"user_id": {"$in": [m["user_id"] for m in team["members"] if m.get("accepted") and m.get("user_id")]}},
                                  {"_id": 0, "name": 1, "avatar_url": 1, "username": 1}).to_list(100)
    return {"user": team_display(team, owner), "event_types": [public_event(e) for e in ets], "members": members}


@api_router.get("/public/teams/{team_slug}/event-types/{slug}")
async def public_team_event_type(team_slug: str, slug: str):
    display, et, hosts, _ = await resolve_event(None, team_slug, slug)
    return {"user": display, "event_type": public_event(et), "hosts": [{"name": u.get("name"), "avatar_url": u.get("avatar_url")} for u, _ in hosts]}


@api_router.get("/public/slots")
async def public_slots(slug: str, start: str, end: str, username: Optional[str] = None, team: Optional[str] = None,
                       reschedule_uid: Optional[str] = None):
    _, et, hosts, _ = await resolve_event(username, team, slug)
    s, e = parse_iso(start), parse_iso(end)
    if e <= s or e - s > timedelta(days=62):
        raise HTTPException(400, "Invalid range")
    if not hosts:
        return {"slots": []}
    return {"slots": sorted((await available_map(et, hosts, s, e, reschedule_uid)).keys())}


# ---------- notifications ----------
async def fire_webhooks(host_id: str, trigger: str, booking: dict):
    hooks = await db.webhooks.find({"user_id": host_id, "active": True, "event_triggers": trigger}, {"_id": 0}).to_list(50)
    payload = {"triggerEvent": trigger, "createdAt": iso(now_utc()), "payload": booking_view(booking)}
    body = json.dumps(payload).encode()
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
        for h in hooks:
            headers = {"Content-Type": "application/json"}
            if h.get("secret"):
                headers["X-Cal-Signature-256"] = hmac.new(h["secret"].encode(), body, hashlib.sha256).hexdigest()
            if not await run_in_threadpool(public_host_url, h["subscriber_url"]):
                continue
            with suppress(Exception):
                await c.post(h["subscriber_url"], content=body, headers=headers)


async def _send(to, kind, booking, host, tz, base, for_host, extra=None):
    try:
        subject, html = emails.render(kind, booking, host, tz, base, for_host, extra or {})
        await outbox.enqueue(to=to, subject=subject, html=html, kind=kind if not for_host or kind.endswith("_host") else f"{kind}_host", booking_uid=booking["uid"])
    except Exception as exc:
        logger.error("email %s failed: %s", kind, exc)


async def gcal_sync(bookings: list, action: str):
    for b in bookings:
        if action == "create" and b["status"] == "accepted" and not b.get("gcal_events"):
            desc = "\n".join([b.get("description") or ""] + [f"{r['label']}: {r['value']}" for r in b.get("responses") or []]).strip()
            events, meet_url = [], None
            wants_meet = (b.get("location") or {}).get("type") == "google_meet"
            for i, hid in enumerate(b.get("host_ids", [])):
                ev = await gcal_client.create_event(hid, b, desc, meet=wants_meet and not meet_url and not events, location=meet_url or "")
                if ev:
                    events.append({"user_id": hid, "event_id": ev["id"]})
                    meet_url = meet_url or (ev["meet_url"] if wants_meet else None)
            update = {"gcal_events": events} if events else {}
            if meet_url:
                b["location"] = {**b["location"], "value": meet_url}
                update["location"] = b["location"]
            if update:
                await db.bookings.update_one({"uid": b["uid"]}, {"$set": update})
        elif action == "delete":
            for ev in b.get("gcal_events") or []:
                await gcal_client.delete_event(ev["user_id"], ev["event_id"])
            if b.get("gcal_events"):
                await db.bookings.update_one({"uid": b["uid"]}, {"$set": {"gcal_events": []}})


def notify(booking: dict, hosts: list, attendee_kind: str, host_kind: Optional[str], trigger: str, base: Optional[str],
           series: Optional[list] = None, gcal: Optional[str] = None, gcal_remove: Optional[list] = None):
    extra = {"series": [b["start_time"] for b in series] if series and len(series) > 1 else []}

    async def run():
        nonlocal booking
        with suppress(Exception):
            if gcal_remove:
                await gcal_sync(gcal_remove, "delete")
            if gcal:
                await gcal_sync(series or [booking], gcal)
                booking = await db.bookings.find_one({"uid": booking["uid"]}, {"_id": 0}) or booking
        jobs = []
        jobs.append(_send(booking["attendee"]["email"], attendee_kind, booking, hosts[0], booking["attendee"]["timezone"], base, False, extra))
        jobs += [_send(g, attendee_kind, booking, hosts[0], booking["attendee"]["timezone"], base, False, extra) for g in booking.get("guests", [])]
        if host_kind:
            jobs += [_send(h["email"], host_kind, booking, h, h.get("timezone") or "UTC", base, True, extra) for h in hosts if h.get("email")]
        jobs += [fire_webhooks(h["user_id"], trigger, booking) for h in hosts]
        for job in jobs:
            with suppress(Exception):
                await job
    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


_tasks: set = set()


# ---------- bookings ----------
def booking_view(b: dict) -> dict:
    return {k: b.get(k) for k in ("id", "uid", "title", "description", "start_time", "end_time", "status", "attendee",
                                   "guests", "notes", "location", "cancellation_reason", "rescheduled", "from_reschedule",
                                   "event_type_id", "event_slug", "length", "created_at", "responses", "recurring_id",
                                   "recurring_index", "recurring_count", "recurring_freq", "host_ids", "team_id", "book_path")}


async def hosts_of(b: dict) -> list:
    users = await db.users.find({"user_id": {"$in": b.get("host_ids") or [b["user_id"]]}}, {"_id": 0}).to_list(50)
    return users or [{"user_id": b["user_id"]}]


_rate: dict = defaultdict(list)


def _ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else "?"))


def rate_limit(request: Request, limit: int = 30, window: int = 3600):
    t = time.time()
    for k in [k for k, v in _rate.items() if not v or t - v[-1] > window]:
        _rate.pop(k, None)
    if len([x for x in _rate.get(_ip(request), []) if t - x < window]) >= limit:
        raise HTTPException(429, "Too many bookings, please try again later")


def count_booking(request: Request):
    _rate[_ip(request)].append(time.time())


def validate_responses(et: dict, answers: dict) -> list:
    out = []
    for f in et.get("booking_fields") or []:
        v = answers.get(f["id"])
        if f["type"] == "checkbox":
            v = bool(v)
            if f.get("required") and not v:
                raise HTTPException(400, f"Please confirm: {f['label']}")
            out.append({"id": f["id"], "label": f["label"], "type": f["type"], "value": "Yes" if v else "No"})
            continue
        v = str(v or "").strip()[:2000]
        if f.get("required") and not v:
            raise HTTPException(400, f"{f['label']} is required")
        if v and f["type"] == "select" and v not in f.get("options", []):
            raise HTTPException(400, f"Invalid option for {f['label']}")
        if v and f["type"] == "phone" and not re.match(r"^\+?[0-9 ()\-.]{6,20}$", v):
            raise HTTPException(400, f"{f['label']} must be a valid phone number")
        if v:
            out.append({"id": f["id"], "label": f["label"], "type": f["type"], "value": v})
    return out


def add_months(dt: datetime, n: int) -> datetime:
    m = dt.month - 1 + n
    y, m = dt.year + m // 12, m % 12 + 1
    import calendar
    return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))


def occurrences(start: datetime, freq: str, count: int) -> list:
    if freq == "monthly":
        return [add_months(start, i) for i in range(count)]
    step = timedelta(weeks=2 if freq == "biweekly" else 1)
    return [start + step * i for i in range(count)]


LOC_LABELS = {"in_person": "In Person (Organizer Address)", "link": "Link meeting", "phone": "Organizer Phone Number",
              "attendee_phone": "Attendee Phone Number", "attendee_in_person": "In Person (Attendee Address)",
              "google_meet": "Google Meet"}


@api_router.post("/public/bookings")
async def create_booking(body: BookingIn, request: Request):
    rate_limit(request)
    display, et, hosts, team = await resolve_event(body.username, body.team, body.slug)
    if not hosts:
        raise HTTPException(409, "No hosts are available for this event")
    start = parse_iso(body.start)
    old = None
    if body.reschedule_uid:
        old = await db.bookings.find_one({"uid": body.reschedule_uid, "event_type_id": et["id"]}, {"_id": 0})
        if not old or old["status"] in ("cancelled", "rejected") or parse_iso(old["end_time"]) < now_utc():
            raise HTTPException(400, "This booking can no longer be rescheduled")
    rec = et.get("recurring") or {}
    count = max(1, min(body.recurring_count, rec.get("max_count", 1))) if rec.get("enabled") and not old else 1
    freq = rec.get("freq", "weekly")
    starts = occurrences(start, freq, count)
    candidates = None
    for occ in starts:
        amap = await available_map(et, hosts, occ, occ + timedelta(minutes=1), body.reschedule_uid)
        avail = amap.get(iso(occ))
        if not avail:
            msg = "This time slot is no longer available. Please pick another time." if occ == start else \
                f"Not all occurrences are available (conflict on {occ.strftime('%b %d')}). Try fewer occurrences or another time."
            raise HTTPException(409, msg)
        candidates = avail if candidates is None else [h for h in candidates if h in avail]
    if not candidates:
        raise HTTPException(409, "No single host is free for every occurrence. Try fewer occurrences.")
    if et.get("scheduling_type") == "collective":
        host_ids = [u["user_id"] for u, _ in hosts]
    elif et.get("scheduling_type") == "round_robin":
        counts = {h: await db.bookings.count_documents({"event_type_id": et["id"], "user_id": h, "status": {"$in": ["accepted", "pending"]}})
                  for h in candidates}
        host_ids = [min(candidates, key=lambda h: (counts[h], candidates.index(h)))]
    else:
        host_ids = [hosts[0][0]["user_id"]]
    host_docs = [u for u, _ in hosts if u["user_id"] in host_ids]
    location = None
    locs = et.get("locations") or []
    if locs:
        loc = locs[body.location_index if 0 <= body.location_index < len(locs) else 0]
        value = body.location_value.strip() if loc["type"].startswith("attendee") else loc["value"]
        if loc["type"].startswith("attendee") and not value:
            raise HTTPException(400, "Please provide the location details")
        location = {"type": loc["type"], "label": LOC_LABELS[loc["type"]], "value": value}
    responses = validate_responses(et, body.responses)
    status = "pending" if et.get("requires_confirmation") else "accepted"
    guests = [] if et.get("disable_guests") else [str(g) for g in body.guests]
    owner_name = display.get("name") if team else (host_docs[0].get("name") or host_docs[0].get("username"))
    rid = str(uuid.uuid4()) if count > 1 else None
    book_path = f"/team/{team['slug']}/{et['slug']}" if team else f"/{display['username']}/{et['slug']}"
    docs = []
    for i, occ in enumerate(starts):
        docs.append({"id": str(uuid.uuid4()), "uid": secrets.token_urlsafe(16), "user_id": host_ids[0], "host_ids": host_ids,
                     "team_id": team["id"] if team else None, "event_type_id": et["id"], "event_slug": et["slug"], "book_path": book_path,
                     "length": et["length"], "title": f"{et['title']} between {owner_name} and {body.name}",
                     "description": et.get("description", ""), "start_time": iso(occ),
                     "end_time": iso(occ + timedelta(minutes=et["length"])), "status": status,
                     "attendee": {"name": body.name, "email": str(body.email), "timezone": body.timezone},
                     "guests": guests, "notes": body.notes, "location": location, "responses": responses,
                     "cancellation_reason": None, "rescheduled": False, "from_reschedule": body.reschedule_uid,
                     "recurring_id": rid, "recurring_index": i if rid else None, "recurring_count": count if rid else None,
                     "recurring_freq": freq if rid else None, **({k: old.get(k) for k in ("recurring_id", "recurring_index", "recurring_count", "recurring_freq")} if old else {}), "workflow_sent": [], "created_at": iso(now_utc()), "active_slot": True})
    if old and old["start_time"] == docs[0]["start_time"]:
        await db.bookings.update_one({"uid": old["uid"]}, {"$unset": {"active_slot": ""}})
    inserted = []
    try:
        for d in docs:
            await db.bookings.insert_one(d)
            d.pop("_id", None)
            inserted.append(d["uid"])
    except DuplicateKeyError:
        if inserted:
            await db.bookings.delete_many({"uid": {"$in": inserted}})
        raise HTTPException(409, "This time slot is no longer available. Please pick another time.")
    count_booking(request)
    base = app_base(request)
    first = docs[0]
    if old:
        await db.bookings.update_one({"uid": old["uid"]}, {"$set": {"status": "cancelled", "rescheduled": True, "cancellation_reason": "Rescheduled"},
                                                            "$unset": {"active_slot": ""}})
        notify(first, host_docs, "rescheduled" if status == "accepted" else "requested",
               "rescheduled" if status == "accepted" else "request_host", "BOOKING_RESCHEDULED", base, gcal="create", gcal_remove=[old])
    elif status == "pending":
        notify(first, host_docs, "requested", "request_host", "BOOKING_REQUESTED", base, series=docs)
    else:
        notify(first, host_docs, "confirmed", "confirmed", "BOOKING_CREATED", base, series=docs, gcal="create")
    return booking_view(first)


async def series_of(b: dict) -> list:
    if not b.get("recurring_id"):
        return [b]
    return await db.bookings.find({"recurring_id": b["recurring_id"], "rescheduled": {"$ne": True}}, {"_id": 0}).sort("start_time", 1).to_list(100)


async def public_booking_payload(b: dict) -> dict:
    hosts = await hosts_of(b)
    et = await db.event_types.find_one({"id": b["event_type_id"]}, {"_id": 0}) or {}
    team = await db.teams.find_one({"id": b["team_id"]}, {"_id": 0}) if b.get("team_id") else None
    user = team_display(team, hosts[0]) if team else public_host(hosts[0])
    series = await series_of(b)
    return {"booking": booking_view(b), "user": {**user, "email": None if team else hosts[0].get("email")},
            "hosts": [{"name": h.get("name"), "email": None if team else h.get("email")} for h in hosts],
            "event_type": public_event(et) if et else None,
            "series": [{"uid": s["uid"], "start_time": s["start_time"], "status": s["status"]} for s in series] if len(series) > 1 else []}


@api_router.get("/public/bookings/{uid}")
async def get_public_booking(uid: str):
    b = await db.bookings.find_one({"uid": uid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    return await public_booking_payload(b)


async def _cancel(b: dict, reason: str, request: Request, by_host: bool, all_remaining: bool = False):
    if b["status"] in ("cancelled", "rejected"):
        raise HTTPException(400, "This booking is already cancelled")
    if parse_iso(b["end_time"]) < now_utc():
        raise HTTPException(400, "Past bookings can't be cancelled")
    q = {"uid": b["uid"]}
    if all_remaining and b.get("recurring_id"):
        q = {"recurring_id": b["recurring_id"], "status": {"$in": ["accepted", "pending"]}, "end_time": {"$gte": iso(now_utc())}}
    targets = await db.bookings.find(q, {"_id": 0}).to_list(100)
    await db.bookings.update_many({"uid": {"$in": [t["uid"] for t in targets]}},
                                  {"$set": {"status": "cancelled", "cancellation_reason": reason or None,
                                            "cancelled_by": "host" if by_host else "attendee"}, "$unset": {"active_slot": ""}})
    b = await db.bookings.find_one({"uid": b["uid"]}, {"_id": 0})
    notify(b, await hosts_of(b), "cancelled", "cancelled", "BOOKING_CANCELLED", app_base(request), series=targets, gcal_remove=targets)
    return b


@api_router.post("/public/bookings/{uid}/cancel")
async def cancel_public_booking(uid: str, body: ReasonIn, request: Request):
    b = await db.bookings.find_one({"uid": uid}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    b = await _cancel(b, body.reason, request, False, body.all_remaining)
    return await public_booking_payload(b)


@api_router.get("/bookings")
async def list_bookings(status: str = Query("upcoming", pattern="^(upcoming|unconfirmed|recurring|past|cancelled)$"),
                        user: dict = Depends(current_user)):
    now = iso(now_utc())
    q: dict = {"host_ids": user["user_id"]}
    sort = [("start_time", 1)]
    if status == "upcoming":
        q.update({"status": {"$in": ["accepted", "pending"]}, "end_time": {"$gte": now}})
    elif status == "unconfirmed":
        q.update({"status": "pending", "end_time": {"$gte": now}})
    elif status == "recurring":
        q.update({"status": {"$in": ["accepted", "pending"]}, "end_time": {"$gte": now}, "recurring_id": {"$ne": None}})
    elif status == "past":
        q.update({"status": {"$in": ["accepted", "pending"]}, "end_time": {"$lt": now}})
        sort = [("start_time", -1)]
    else:
        q.update({"status": {"$in": ["cancelled", "rejected"]}})
        sort = [("start_time", -1)]
    rows = await db.bookings.find(q, {"_id": 0}).sort(sort).to_list(1000)
    return [booking_view(b) for b in rows]


async def own_booking(bid: str, user: dict) -> dict:
    b = await db.bookings.find_one({"id": bid, "host_ids": user["user_id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    return b


@api_router.post("/bookings/{bid}/confirm")
async def confirm_booking(bid: str, request: Request, user: dict = Depends(current_user)):
    b = await own_booking(bid, user)
    if b["status"] != "pending":
        raise HTTPException(400, "Only unconfirmed bookings can be confirmed")
    targets = [s for s in await series_of(b) if s["status"] == "pending"]
    for t in targets:
        if await db.bookings.find_one({"host_ids": {"$in": t["host_ids"]}, "status": "accepted", "id": {"$ne": t["id"]},
                                       "start_time": {"$lt": t["end_time"]}, "end_time": {"$gt": t["start_time"]}}):
            raise HTTPException(409, "You already have an accepted booking at this time")
    await db.bookings.update_many({"id": {"$in": [t["id"] for t in targets]}}, {"$set": {"status": "accepted"}})
    for t in targets:
        t["status"] = "accepted"
    b["status"] = "accepted"
    notify(b, await hosts_of(b), "confirmed", None, "BOOKING_CREATED", app_base(request), series=targets, gcal="create")
    return booking_view(b)


@api_router.post("/bookings/{bid}/reject")
async def reject_booking(bid: str, body: ReasonIn, request: Request, user: dict = Depends(current_user)):
    b = await own_booking(bid, user)
    if b["status"] != "pending":
        raise HTTPException(400, "Only unconfirmed bookings can be rejected")
    targets = [s for s in await series_of(b) if s["status"] == "pending"]
    await db.bookings.update_many({"id": {"$in": [t["id"] for t in targets]}},
                                  {"$set": {"status": "rejected", "cancellation_reason": body.reason or None}, "$unset": {"active_slot": ""}})
    b.update(status="rejected", cancellation_reason=body.reason or None)
    notify(b, await hosts_of(b), "rejected", None, "BOOKING_REJECTED", app_base(request), series=targets)
    return booking_view(b)


@api_router.post("/bookings/{bid}/cancel")
async def cancel_booking(bid: str, body: ReasonIn, request: Request, user: dict = Depends(current_user)):
    b = await own_booking(bid, user)
    return booking_view(await _cancel(b, body.reason, request, True, body.all_remaining))


# ---------- teams ----------
class TeamIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    slug: Optional[str] = Field(None, max_length=60)
    bio: Optional[str] = Field(None, max_length=1000)


class InviteIn(BaseModel):
    email: EmailStr
    role: str = Field("member", pattern="^(member|admin)$")


def member_of(team: dict, user: dict) -> Optional[dict]:
    return next((m for m in team["members"] if m.get("user_id") == user["user_id"] and m.get("accepted")), None)


async def get_team_for(tid: str, user: dict, admin: bool = False) -> dict:
    team = await db.teams.find_one({"id": tid, "members": {"$elemMatch": {"user_id": user["user_id"], "accepted": True}}}, {"_id": 0})
    if not team:
        raise HTTPException(404, "Team not found")
    if admin and member_of(team, user)["role"] not in ("owner", "admin"):
        raise HTTPException(403, "Only team owners and admins can do this")
    return team


async def admin_team_ids(uid: str) -> list:
    rows = await db.teams.find({"members": {"$elemMatch": {"user_id": uid, "accepted": True, "role": {"$in": ["owner", "admin"]}}}},
                               {"_id": 0, "id": 1}).to_list(200)
    return [r["id"] for r in rows]


async def team_slug_ok(slug: str, exclude: Optional[str] = None) -> str:
    slug = slugify(slug)
    if len(slug) < 2:
        raise HTTPException(400, "Team URL must be at least 2 characters")
    q = {"slug": slug}
    if exclude:
        q["id"] = {"$ne": exclude}
    if await db.teams.find_one(q):
        raise HTTPException(409, "This team URL is already taken")
    return slug


@api_router.get("/teams")
async def list_teams(user: dict = Depends(current_user)):
    teams = await db.teams.find({"members": {"$elemMatch": {"user_id": user["user_id"], "accepted": True}}}, {"_id": 0}).to_list(200)
    invites = await db.teams.find({"members": {"$elemMatch": {"email": (user.get("email") or "").lower(), "accepted": False}}},
                                  {"_id": 0, "id": 1, "name": 1, "slug": 1}).to_list(50) if user.get("email") else []
    return {"teams": [{**t, "my_role": member_of(t, user)["role"], "member_count": sum(1 for m in t["members"] if m.get("accepted"))} for t in teams],
            "invites": invites}


@api_router.post("/teams")
async def create_team(body: TeamIn, user: dict = Depends(current_user)):
    if not body.name:
        raise HTTPException(400, "Team name is required")
    doc = {"id": str(uuid.uuid4()), "name": body.name, "slug": await team_slug_ok(body.slug or body.name), "bio": body.bio or "",
           "owner_id": user["user_id"], "created_at": iso(now_utc()),
           "members": [{"user_id": user["user_id"], "email": (user.get("email") or "").lower(), "role": "owner", "accepted": True}]}
    try:
        await db.teams.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(409, "This team URL is already taken")
    doc.pop("_id", None)
    return doc


@api_router.get("/teams/{tid}")
async def get_team(tid: str, user: dict = Depends(current_user)):
    team = await get_team_for(tid, user)
    users = {u["user_id"]: u for u in await db.users.find({"user_id": {"$in": [m["user_id"] for m in team["members"] if m.get("user_id")]}},
                                                           {"_id": 0, "user_id": 1, "name": 1, "username": 1, "avatar_url": 1}).to_list(200)}
    members = [{**m, "name": users.get(m.get("user_id"), {}).get("name"), "username": users.get(m.get("user_id"), {}).get("username"),
                "avatar_url": users.get(m.get("user_id"), {}).get("avatar_url")} for m in team["members"]]
    ets = await db.event_types.find({"team_id": tid}, {"_id": 0}).sort("created_at", 1).to_list(200)
    return {**team, "members": members, "my_role": member_of(team, user)["role"], "event_types": ets}


@api_router.patch("/teams/{tid}")
async def update_team(tid: str, body: TeamIn, user: dict = Depends(current_user)):
    await get_team_for(tid, user, admin=True)
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "slug" in data:
        data["slug"] = await team_slug_ok(data["slug"], tid)
    if data:
        await db.teams.update_one({"id": tid}, {"$set": data})
    return await get_team(tid, user)


@api_router.delete("/teams/{tid}")
async def delete_team(tid: str, user: dict = Depends(current_user)):
    team = await get_team_for(tid, user)
    if team["owner_id"] != user["user_id"]:
        raise HTTPException(403, "Only the team owner can delete the team")
    await db.event_types.delete_many({"team_id": tid})
    await db.teams.delete_one({"id": tid})
    return {"ok": True}


@api_router.post("/teams/{tid}/invite")
async def invite_member(tid: str, body: InviteIn, request: Request, user: dict = Depends(current_user)):
    team = await get_team_for(tid, user, admin=True)
    email = str(body.email).lower()
    if any(m["email"] == email for m in team["members"]):
        raise HTTPException(409, "This person is already a member or invited")
    if len(team["members"]) >= 50:
        raise HTTPException(400, "Teams can have up to 50 members")
    await db.teams.update_one({"id": tid}, {"$push": {"members": {"user_id": None, "email": email, "role": body.role, "accepted": False}}})
    base = app_base(request)

    async def send():
        try:
            subject, html = emails.render_invite(team["name"], user.get("name") or user.get("email"), base)
            await outbox.enqueue(to=email, subject=subject, html=html, kind="team_invite")
        except Exception as exc:
            logger.error("invite email failed: %s", exc)
    t = asyncio.create_task(send())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return await get_team(tid, user)


@api_router.delete("/teams/{tid}/members/{email}")
async def remove_member(tid: str, email: str, user: dict = Depends(current_user)):
    team = await get_team_for(tid, user)
    email = email.lower()
    target = next((m for m in team["members"] if m["email"] == email), None)
    if not target:
        raise HTTPException(404, "Member not found")
    is_self = target.get("user_id") == user["user_id"]
    if target["role"] == "owner":
        raise HTTPException(400, "The team owner can't be removed")
    if not is_self and member_of(team, user)["role"] not in ("owner", "admin"):
        raise HTTPException(403, "Only team owners and admins can do this")
    await db.teams.update_one({"id": tid}, {"$pull": {"members": {"email": email}}})
    if target.get("user_id"):
        await db.event_types.update_many({"team_id": tid}, {"$pull": {"host_ids": target["user_id"]}})
    return {"ok": True}


async def _invite_for(tid: str, user: dict) -> dict:
    email = (user.get("email") or "").lower()
    team = await db.teams.find_one({"id": tid, "members": {"$elemMatch": {"email": email, "accepted": False}}}, {"_id": 0})
    if not email or not team:
        raise HTTPException(404, "Invitation not found")
    return team


@api_router.post("/teams/{tid}/accept")
async def accept_invite(tid: str, user: dict = Depends(current_user)):
    await _invite_for(tid, user)
    await db.teams.update_one({"id": tid, "members.email": user["email"].lower()},
                              {"$set": {"members.$.accepted": True, "members.$.user_id": user["user_id"]}})
    return {"ok": True}


@api_router.post("/teams/{tid}/decline")
async def decline_invite(tid: str, user: dict = Depends(current_user)):
    await _invite_for(tid, user)
    await db.teams.update_one({"id": tid}, {"$pull": {"members": {"email": user["email"].lower(), "accepted": False}}})
    return {"ok": True}


@api_router.post("/teams/{tid}/event-types")
async def create_team_event_type(tid: str, body: EventTypeIn, user: dict = Depends(current_user)):
    await get_team_for(tid, user, admin=True)
    if not body.title or not body.length:
        raise HTTPException(400, "Title and duration are required")
    owner_key = f"team:{tid}"
    doc = new_event_type(owner_key, body.title, await unique_slug(owner_key, body.slug or body.title), body.length, body.description or "")
    doc.update(team_id=tid, scheduling_type=body.scheduling_type or "round_robin")
    await db.event_types.insert_one(doc)
    doc.pop("_id", None)
    return doc


# ---------- workflows (cron) ----------
WORKFLOW_WINDOWS = {"before_24h": timedelta(hours=24), "before_1h": timedelta(hours=1)}


async def run_workflows():
    now = now_utc()
    ets = {e["id"]: e for e in await db.event_types.find({"workflows": {"$elemMatch": {"enabled": True}}}, {"_id": 0}).to_list(5000)}
    for et in ets.values():
        for step in et["workflows"]:
            if not step.get("enabled"):
                continue
            trig = step["trigger"]
            q = {"event_type_id": et["id"], "status": "accepted", "workflow_sent": {"$ne": trig}}
            if trig == "after_end":
                q["end_time"] = {"$lte": iso(now), "$gte": iso(now - timedelta(hours=24))}
            else:
                w = WORKFLOW_WINDOWS[trig]
                q["start_time"] = {"$gt": iso(now), "$lte": iso(now + w)}
                q["created_at"] = {"$lte": iso(now - timedelta(minutes=5))}
            for b in await db.bookings.find(q, {"_id": 0}).to_list(1000):
                if trig != "after_end" and parse_iso(b["created_at"]) > parse_iso(b["start_time"]) - WORKFLOW_WINDOWS[trig]:
                    await db.bookings.update_one({"uid": b["uid"]}, {"$addToSet": {"workflow_sent": trig}})
                    continue
                r = await db.bookings.update_one({"uid": b["uid"], "workflow_sent": {"$ne": trig}}, {"$addToSet": {"workflow_sent": trig}})
                if not r.modified_count:
                    continue
                host = (await hosts_of(b))[0]
                sent = None
                try:
                    subject, html = emails.render_custom(step, b, host, app_base_url)
                    sent = await outbox.enqueue(to=b["attendee"]["email"], subject=subject, html=html, kind=f"workflow_{trig}", booking_uid=b["uid"])
                except Exception as exc:
                    logger.error("workflow %s failed for %s: %s", trig, b["uid"], exc)
                if not sent:  # retry on the next cron run
                    await db.bookings.update_one({"uid": b["uid"]}, {"$pull": {"workflow_sent": trig}})


_cron_runs: set = set()


@api_router.post("/cron/workflows")
async def cron_workflows(request: Request):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    auth = request.headers.get("authorization", "")
    secret = os.environ.get("WEBHOOK_CRON_SECRET", "")
    if not secret or not auth.lower().startswith("bearer ") or not hmac.compare_digest(auth[7:], secret):
        raise HTTPException(401, "Unauthorized")
    run_id = request.headers.get("x-webhook-id") or str(uuid.uuid4())
    global app_base_url
    app_base_url = app_base(request) or app_base_url
    if run_id in _cron_runs:
        return {"ok": True, "duplicate": True}
    outbox._wake.set()
    _cron_runs.add(run_id)
    t = asyncio.create_task(run_workflows())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return {"ok": True}


app_base_url: Optional[str] = None


# ---------- webhooks ----------
@api_router.get("/webhooks")
async def list_webhooks(user: dict = Depends(current_user)):
    return await db.webhooks.find({"user_id": user["user_id"]}, {"_id": 0}).sort("created_at", 1).to_list(100)


@api_router.post("/webhooks")
async def create_webhook(body: WebhookIn, user: dict = Depends(current_user)):
    if not body.subscriber_url:
        raise HTTPException(400, "Subscriber URL is required")
    doc = {"id": str(uuid.uuid4()), "user_id": user["user_id"], "subscriber_url": body.subscriber_url,
           "event_triggers": body.event_triggers if body.event_triggers is not None else TRIGGERS,
           "active": True if body.active is None else body.active, "secret": body.secret or "",
           "created_at": iso(now_utc())}
    await db.webhooks.insert_one(doc)
    doc.pop("_id", None)
    return doc


@api_router.patch("/webhooks/{wid}")
async def update_webhook(wid: str, body: WebhookIn, user: dict = Depends(current_user)):
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    r = await db.webhooks.update_one({"id": wid, "user_id": user["user_id"]}, {"$set": data}) if data else None
    w = await db.webhooks.find_one({"id": wid, "user_id": user["user_id"]}, {"_id": 0})
    if not w:
        raise HTTPException(404, "Webhook not found")
    return w


@api_router.delete("/webhooks/{wid}")
async def delete_webhook(wid: str, user: dict = Depends(current_user)):
    r = await db.webhooks.delete_one({"id": wid, "user_id": user["user_id"]})
    if not r.deleted_count:
        raise HTTPException(404, "Webhook not found")
    return {"ok": True}


@api_router.post("/webhooks/{wid}/ping")
async def ping_webhook(wid: str, user: dict = Depends(current_user)):
    w = await db.webhooks.find_one({"id": wid, "user_id": user["user_id"]}, {"_id": 0})
    if not w:
        raise HTTPException(404, "Webhook not found")
    body = json.dumps({"triggerEvent": "PING", "createdAt": iso(now_utc()), "payload": {}}).encode()
    headers = {"Content-Type": "application/json"}
    if w.get("secret"):
        headers["X-Cal-Signature-256"] = hmac.new(w["secret"].encode(), body, hashlib.sha256).hexdigest()
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            r = await c.post(w["subscriber_url"], content=body, headers=headers)
        return {"ok": r.status_code < 400, "status": r.status_code}
    except Exception:
        return {"ok": False, "status": 0}


app.include_router(api_router)
app.include_router(clerk_router)
app.include_router(gcal.make_router(db, current_user))

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')


@app.on_event("startup")
async def start_index_build():
    app.state.index_task = asyncio.create_task(ensure_indexes())
    app.state.outbox_task = outbox.start()


@app.on_event("shutdown")
async def shutdown_db_client():
    app.state.index_task.cancel()
    app.state.outbox_task.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.index_task
    client.close()
