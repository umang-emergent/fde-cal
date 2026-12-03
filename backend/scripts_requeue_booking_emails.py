"""Re-queue booking confirmation emails for a booking uid (used to recover emails dropped before the outbox existed)."""
import asyncio
import os
import sys

from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
import emails  # noqa: E402
from outbox import EmailOutbox  # noqa: E402


async def main(uid: str, base: str):
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    b = await db.bookings.find_one({"uid": uid}, {"_id": 0})
    hosts = await db.users.find({"user_id": {"$in": b["host_ids"]}}, {"_id": 0}).to_list(20)
    ob = EmailOutbox(db)
    kind = "confirmed" if b["status"] == "accepted" else "requested"
    s, h = emails.render(kind, b, hosts[0], b["attendee"]["timezone"], base, False, {})
    print("attendee", await ob.enqueue(to=b["attendee"]["email"], subject=s, html=h, kind=kind, booking_uid=uid))
    for g in b.get("guests", []):
        print("guest", await ob.enqueue(to=g, subject=s, html=h, kind=kind, booking_uid=uid))
    for host in hosts:
        s, h = emails.render(kind if kind == "confirmed" else "request_host", b, host, host.get("timezone") or "UTC", base, True, {})
        print("host", await ob.enqueue(to=host["email"], subject=s, html=h, kind=f"{kind}_host", booking_uid=uid))


asyncio.run(main(sys.argv[1], sys.argv[2]))
