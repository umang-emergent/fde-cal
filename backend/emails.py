import os
import re
import ipaddress
import logging
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
from datetime import datetime

import asyncio

import httpx

logger = logging.getLogger(__name__)

EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_KEY = os.environ.get("EMERGENT_EMAIL_KEY", "")
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan(); scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} ≠ real link host {real!r} (G3)")


last_retry_after: float | None = None


async def deliver(*, to: str, subject: str, html: str) -> tuple[bool, str, str]:
    """One delivery attempt. Returns (ok, code, detail); code 'permanent' means do not retry."""
    _assert_safe_email(subject, html)
    payload = {"to": [to], "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if EMAIL_REPLY_TO:
        payload["contact_email"] = EMAIL_REPLY_TO
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{EMAIL_BASE_URL}/api/v1/email/send", headers={"X-Email-Key": EMAIL_KEY}, json=payload)
    except httpx.HTTPError as exc:
        return False, "network", str(exc)[:300]
    if resp.status_code < 400:
        try:
            return True, "", resp.json().get("id", "")
        except ValueError:
            return True, "", ""
    try:
        code = resp.json().get("code", "")
    except ValueError:
        code = ""
    if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
        logger.warning("Email paused: %s (%s)", code, resp.status_code)
        return False, code, resp.text[:300]
    if resp.status_code == 429:
        global last_retry_after
        try:
            last_retry_after = float(resp.headers.get("retry-after", "") or 0) or None
        except ValueError:
            last_retry_after = None
        return False, "rate_limited", resp.text[:300]
    if resp.status_code >= 500:
        return False, code or str(resp.status_code), resp.text[:300]
    return False, "permanent", f"{resp.status_code} {resp.text[:300]}"


async def send_email(*, to: str, subject: str, html: str, reply_to: str | None = None) -> str | None:
    _assert_safe_email(subject, html)
    payload = {"to": [to], "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if reply_to or EMAIL_REPLY_TO:
        payload["contact_email"] = reply_to or EMAIL_REPLY_TO
    async with httpx.AsyncClient(timeout=30) as client:
        for attempt in range(4):
            resp = await client.post(f"{EMAIL_BASE_URL}/api/v1/email/send",
                                     headers={"X-Email-Key": EMAIL_KEY}, json=payload)
            if resp.status_code != 429:
                break
            await asyncio.sleep(1.5 * (attempt + 1))
    if resp.status_code >= 400:
        try:
            code = resp.json().get("code", "")
        except ValueError:
            code = ""
        if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
            logger.warning("Email paused: %s (%s)", code, resp.status_code)
        else:
            logger.error("Email send failed: %s %s", resp.status_code, resp.text[:300])
        return None
    return resp.json().get("id")


def _when(booking: dict, tz: str) -> str:
    z = ZoneInfo(tz)
    s = datetime.fromisoformat(booking["start_time"].replace("Z", "+00:00")).astimezone(z)
    e = datetime.fromisoformat(booking["end_time"].replace("Z", "+00:00")).astimezone(z)
    return f"{s.strftime('%A, %B %d, %Y')} · {s.strftime('%I:%M %p').lstrip('0')} - {e.strftime('%I:%M %p').lstrip('0')} ({tz})"


HEADLINES = {
    "confirmed": "Your event has been scheduled",
    "requested": "Your booking has been submitted",
    "request_host": "New event request awaiting your confirmation",
    "rescheduled": "Your event has been rescheduled",
    "cancelled": "Your event has been cancelled",
    "rejected": "Your booking request was declined",
}


def render(kind: str, booking: dict, host: dict, tz: str, base: str | None, for_host: bool, extra: dict | None = None) -> tuple[str, str]:
    title = escape(booking["title"])
    headline = HEADLINES[kind]
    loc = booking.get("location") or {}
    loc_txt = escape(loc.get("value") or loc.get("label") or "") if loc else ""
    rows = [("What", title), ("When", escape(_when(booking, tz))),
            ("Who", f"{escape(host.get('name') or '')} (Organizer)<br>{escape(booking['attendee']['name'])} &lt;{escape(booking['attendee']['email'])}&gt;")]
    if loc_txt and re.match(r"^https://[^\s\"<>]+$", loc.get("value") or ""):
        label = "Join Google Meet" if loc.get("type") == "google_meet" else loc_txt
        rows.append(("Where", f'<a href="{loc_txt}" style="color:#111827">{label}</a><br><span style="color:#6b7280;font-size:12px">{loc_txt}</span>'))
    elif loc_txt:
        rows.append(("Where", loc_txt))
    series = (extra or {}).get("series") or []
    if len(series) > 1:
        rows.append(("Repeats", f"{len(series)} occurrences, {escape((booking.get('recurring_freq') or 'weekly'))}"))
    if booking.get("notes"):
        rows.append(("Additional notes", escape(booking["notes"])))
    for r in booking.get("responses") or []:
        rows.append((escape(r["label"]), escape(r["value"])))
    if booking.get("cancellation_reason") and kind in ("cancelled", "rejected"):
        rows.append(("Reason", escape(booking["cancellation_reason"])))
    rows_html = "".join(
        f'<tr><td style="padding:8px 0;color:#6b7280;font-size:13px;width:130px;vertical-align:top">{k}</td>'
        f'<td style="padding:8px 0;color:#111827;font-size:14px">{v}</td></tr>' for k, v in rows)
    link = ""
    if base:
        if for_host:
            link = f'<p style="margin-top:24px"><a href="{base}/bookings/upcoming" style="background:#111827;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none;font-size:14px">Open bookings</a></p>'
        elif kind in ("confirmed", "requested", "rescheduled"):
            link = (f'<p style="margin-top:24px;font-size:13px;color:#374151">Need to make a change? '
                    f'<a href="{base}/reschedule/{booking["uid"]}" style="color:#111827">Reschedule</a> or '
                    f'<a href="{base}/booking/{booking["uid"]}?cancel=true" style="color:#111827">Cancel</a></p>')
    html = (f'<table role="presentation" width="100%" style="background:#f3f4f6;padding:32px 0"><tr><td align="center">'
            f'<table role="presentation" width="560" style="background:#ffffff;border:1px solid #e5e7eb;border-radius:8px;padding:32px;font-family:Arial,sans-serif">'
            f'<tr><td><h1 style="font-size:20px;color:#111827;margin:0 0 20px">{headline}</h1>'
            f'<table role="presentation" width="100%">{rows_html}</table>{link}'
            f'<p style="margin-top:32px;font-size:12px;color:#9ca3af">Sent by {escape(EMAIL_FROM_NAME)}.</p>'
            f'</td></tr></table></td></tr></table>')
    subject = f"{headline}: {booking['title']}"
    return subject, html


def _wrap(inner: str) -> str:
    return (f'<table role="presentation" width="100%" style="background:#f3f4f6;padding:32px 0"><tr><td align="center">'
            f'<table role="presentation" width="560" style="background:#ffffff;border:1px solid #e5e7eb;border-radius:8px;padding:32px;font-family:Arial,sans-serif">'
            f'<tr><td>{inner}<p style="margin-top:32px;font-size:12px;color:#9ca3af">Sent by {escape(EMAIL_FROM_NAME)}.</p>'
            f'</td></tr></table></td></tr></table>')


def render_invite(team_name: str, inviter: str, base: str | None) -> tuple[str, str]:
    link = (f'<p style="margin-top:24px"><a href="{base}/teams" style="background:#111827;color:#fff;padding:10px 16px;'
            f'border-radius:6px;text-decoration:none;font-size:14px">View invitation</a></p>') if base else ""
    inner = (f'<h1 style="font-size:20px;color:#111827;margin:0 0 16px">You have been invited to join {escape(team_name)}</h1>'
             f'<p style="font-size:14px;color:#374151">{escape(inviter)} invited you to schedule together on {escape(EMAIL_FROM_NAME)}. '
             f'Sign in or create an account with this email address to accept.</p>{link}')
    return f"{inviter} invited you to join {team_name}", _wrap(inner)


_URL_RE = re.compile(r"(https?://|www\.)\S+", re.I)


def render_custom(step: dict, booking: dict, host: dict, base: str | None) -> tuple[str, str]:
    tz = booking["attendee"]["timezone"]
    s = datetime.fromisoformat(booking["start_time"].replace("Z", "+00:00")).astimezone(ZoneInfo(tz))
    loc = booking.get("location") or {}
    values = {"ATTENDEE_NAME": booking["attendee"]["name"], "ORGANIZER_NAME": host.get("name") or "",
              "EVENT_NAME": booking["title"].split(" between ")[0], "EVENT_DATE": s.strftime("%A, %B %d, %Y"),
              "EVENT_TIME": s.strftime("%I:%M %p").lstrip("0"), "TIMEZONE": tz,
              "LOCATION": loc.get("value") or loc.get("label") or "-"}

    def fill(t: str) -> str:
        t = t or ""
        for k, v in values.items():
            t = t.replace("{" + k + "}", v)
        return _URL_RE.sub("", t)
    subject = fill(step.get("subject") or "Reminder: {EVENT_NAME}")[:200]
    body = escape(fill(step.get("body") or "")).replace("\n", "<br>")
    link = ""
    if base and step["trigger"] != "after_end":
        link = (f'<p style="margin-top:24px;font-size:13px;color:#374151">Need to make a change? '
                f'<a href="{base}/booking/{booking["uid"]}" style="color:#111827">View booking</a></p>')
    if loc.get("type") == "google_meet" and re.match(r"^https://meet\.google\.com/[a-z0-9-]+$", loc.get("value") or ""):
        link = f'<p style="margin-top:16px"><a href="{loc["value"]}" style="color:#111827">Join Google Meet</a></p>' + link
    inner = (f'<p style="font-size:14px;color:#111827;line-height:1.6">{body}</p>'
             f'<p style="font-size:13px;color:#6b7280">{escape(_when(booking, tz))}</p>{link}')
    return subject, _wrap(inner)
