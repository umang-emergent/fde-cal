# Cal.diy clone — PRD

## Original problem statement
Recreate https://github.com/umang-emergent/fde-ops-hub (a port of cal.diy, the open-source Cal.com fork; Next.js + tRPC + Prisma/PostgreSQL monorepo) with the same features, using MongoDB instead of PostgreSQL. Use Next.js if the original is entirely Next.js.

## Decisions
- Original verified as an all-Next.js monorepo. This platform supports React (CRA) + FastAPI + MongoDB, with /api routed to FastAPI, so the app was rebuilt on that stack. MongoDB replaces PostgreSQL.
- Auth: Emergent-managed Clerk (email/password + Google).
- Email: Emergent-managed Resend (confirmation, request, reschedule, cancel and reject emails to attendee, guests and host).
- User chose not to deploy yet.

## Architecture
- backend/server.py: users/me, onboarding, event types, schedules (weekly hours + date overrides), slot engine (timezone, min notice, buffers, intervals, future limit), public booking/cancel/reschedule, host bookings actions, webhooks (HMAC signature, SSRF guard).
- backend/emails.py: managed email gate and templates. backend/clerk_auth.py: Clerk auth.
- frontend: pages for Onboarding, EventTypes(+detail), Bookings tabs, Availability(+detail), Apps, Settings (profile/general/appearance/webhooks), public profile /:username, booking page /:username/:slug, /booking/:uid, /reschedule/:uid.

## Implemented (2026-12-03)
- All of the above. Tested: backend 30/30, all frontend flows pass. Fixes after testing: timezone search, email 429 retry, DB-level double-booking guard, webhook SSRF block, confirm-conflict check, rate limit counting only successful bookings.

## Iteration 2 (2026-12-03)
- Google Calendar sync (backend/gcal.py): OAuth2 connect/disconnect on Apps page, freeBusy blocks slots, events created on confirmed bookings, deleted on cancel/reschedule. Inactive until GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are added (redirect URI shown on Apps card).
- Custom booking questions (text, long text, phone, dropdown, checkbox; required/optional) shown in bookings list, success page, emails, Google event description.
- Teams: create, invite by email (invite email), accept/decline, roles owner/admin/member, team event types with Round Robin (least-booked host) or Collective (all hosts free), public /team/:slug pages.
- Recurring events: weekly/biweekly/monthly, attendee picks occurrences up to host max, cancel one or all remaining, Recurring bookings tab.
- Workflows: 24h/1h reminders + follow-up with per-event custom subject/body placeholders; platform cron every 15 min -> POST /api/cron/workflows (.emergent/crons.yml).
- Tests: 48/48 backend, all UI flows pass.

## Iteration 3 (2026-12-03)
- Google OAuth keys saved (secrets). Google Meet: 'Google Meet' location (only offered when host's Google Calendar is connected); confirmed bookings create a Calendar event with conferenceData hangoutsMeet; Meet URL saved to booking location, shown on confirmation page (polls until ready), bookings list and emails/reminders. Apps Google Meet card active when Calendar connected. Tests 65/65 (Google API mocked; real OAuth pending redirect URI registration).

## Iteration 4 (2026-12-03) - email reliability
- Root cause of missing booking emails: managed email provider returned 429 rate_limited; old sender gave up after ~15s.
- Added durable MongoDB outbox (backend/outbox.py, collection email_outbox): every email enqueued, background worker sends oldest-first with throttle, queue-wide pause on 429 (Retry-After or 10s..300s), retries with backoff up to 40 attempts, recovers stuck jobs. Test addresses (+clerk_test@, @resend.dev, @example.*, .test) are stored as 'skipped' so automated tests don't use the real quota.
- Re-sent the missed emails for booking NukEA17UQmjWKkUCE7AxbA (provider accepted with message ids).

## Backlog
- P1: Outlook calendar, Cal Video, seats
- P2: API keys, payments (Stripe), embeds, SMS reminders
