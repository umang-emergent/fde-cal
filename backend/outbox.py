import asyncio
import logging
import re
from pymongo import ReturnDocument
import uuid
from datetime import datetime, timedelta, timezone

try:
    from backend import emails
except ModuleNotFoundError:
    import emails

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 40
SEND_GAP_SECONDS = 0.7
TEST_ADDRESS = re.compile(r"(\+clerk_test@|@resend\.dev$|@example\.(com|org|net)$|\.test$)", re.I)
BILLING_CODES = ("insufficient_credits", "integration_disabled", "daily_limit_reached")


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _backoff(attempts: int, code: str) -> timedelta:
    if code in BILLING_CODES:
        return timedelta(hours=1)
    return timedelta(seconds=min(5 * 2 ** max(attempts - 1, 0), 900))


class EmailOutbox:
    """Durable queue: every email is stored first, then delivered with throttling and retries."""

    def __init__(self, db):
        self.db = db
        self._wake = asyncio.Event()
        self._task = None
        self.paused_until: datetime | None = None
        self._rate_hits = 0

    async def enqueue(self, *, to: str, subject: str, html: str, kind: str, booking_uid: str | None = None) -> str:
        emails._assert_safe_email(subject, html)
        now = datetime.now(timezone.utc)
        doc = {"id": str(uuid.uuid4()), "to": to, "subject": subject, "html": html, "kind": kind,
               "booking_uid": booking_uid, "status": "skipped" if TEST_ADDRESS.search(to) else "pending", "attempts": 0, "last_error": None,
               "next_attempt_at": _iso(now), "created_at": _iso(now), "sent_at": None, "provider_id": None}
        await self.db.email_outbox.insert_one(doc)
        self._wake.set()
        return doc["id"]

    async def _claim(self):
        now = _iso(datetime.now(timezone.utc))
        return await self.db.email_outbox.find_one_and_update(
            {"status": "pending", "next_attempt_at": {"$lte": now}},
            {"$set": {"status": "sending", "claimed_at": now}, "$inc": {"attempts": 1}},
            sort=[("created_at", 1), ("_id", 1)], projection={"_id": 0}, return_document=ReturnDocument.AFTER)

    async def recover_stale(self):
        stale = _iso(datetime.now(timezone.utc) - timedelta(minutes=2))
        await self.db.email_outbox.update_many({"status": "sending", "claimed_at": {"$lt": stale}}, {"$set": {"status": "pending"}})

    async def process_due(self, limit: int = 200) -> int:
        sent = 0
        await self.recover_stale()
        if self.paused_until and datetime.now(timezone.utc) >= self.paused_until:
            self.paused_until = None
        for _ in range(limit):
            if self.paused_until and datetime.now(timezone.utc) < self.paused_until:
                break
            job = await self._claim()
            if not job:
                break
            try:
                ok, code, detail = await emails.deliver(to=job["to"], subject=job["subject"], html=job["html"])
            except ValueError as exc:
                ok, code, detail = False, "permanent", str(exc)[:300]
            except Exception as exc:
                ok, code, detail = False, "error", str(exc)[:300]
            now = datetime.now(timezone.utc)
            if code == "rate_limited":
                # Pause the whole queue; the job keeps its place in line and the attempt is not counted.
                self._rate_hits += 1
                wait = emails.last_retry_after or min(10 * 2 ** (self._rate_hits - 1), 300)
                self.paused_until = now + timedelta(seconds=wait)
                await self.db.email_outbox.update_one({"id": job["id"]}, {"$set": {"status": "pending", "last_error": detail},
                                                                          "$inc": {"attempts": -1, "rate_limited_count": 1}})
                logger.warning("email provider rate limited; pausing queue for %ss", wait)
                break
            self._rate_hits = 0
            if ok:
                sent += 1
                await self.db.email_outbox.update_one({"id": job["id"]}, {"$set": {
                    "status": "sent", "sent_at": _iso(now), "provider_id": detail, "last_error": None}})
                logger.info("email %s (%s) delivered to %s", job["id"], job["kind"], job["to"])
            elif code == "permanent" or job["attempts"] >= MAX_ATTEMPTS:
                await self.db.email_outbox.update_one({"id": job["id"]}, {"$set": {"status": "failed", "last_error": detail}})
                logger.error("email %s (%s) to %s failed permanently: %s", job["id"], job["kind"], job["to"], detail)
            else:
                retry = now + _backoff(job["attempts"], code)
                await self.db.email_outbox.update_one({"id": job["id"]}, {"$set": {
                    "status": "pending", "next_attempt_at": _iso(retry), "last_error": detail}})
                logger.warning("email %s (%s) to %s deferred (%s), retry at %s", job["id"], job["kind"], job["to"], code, _iso(retry))
            await asyncio.sleep(SEND_GAP_SECONDS)
        return sent

    async def _loop(self):
        while True:
            try:
                await self.process_due()
            except Exception as exc:
                logger.error("email outbox loop error: %s", exc)
            self._wake.clear()
            try:
                timeout = 5
                if self.paused_until:
                    timeout = max(1, min(300, (self.paused_until - datetime.now(timezone.utc)).total_seconds()))
                await asyncio.wait_for(self._wake.wait() if not self.paused_until else asyncio.sleep(timeout), timeout=timeout + 1)
            except asyncio.TimeoutError:
                pass

    def start(self):
        self._task = asyncio.create_task(self._loop())
        return self._task
