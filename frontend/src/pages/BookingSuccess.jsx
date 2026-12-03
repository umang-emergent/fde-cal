import { useEffect, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Check, X, Clock } from "lucide-react";
import { Spinner } from "@/components/Protected";
import { Textarea } from "@/components/ui/textarea";
import { publicApi, errMsg } from "@/lib/api";
import { browserTz, dayjs, fmtTime } from "@/lib/time";
import { NotFound, PoweredBy, useBrandTheme } from "@/pages/PublicProfile";

const HEAD = {
  accepted: { icon: Check, cls: "bg-emerald-100 text-emerald-700", title: "This meeting is scheduled", sub: "We sent an email with a calendar invitation with the details to everyone." },
  pending: { icon: Clock, cls: "bg-amber-100 text-amber-700", title: "Booking submitted", sub: (u) => `${u.name} still needs to confirm or reject the booking.` },
  cancelled: { icon: X, cls: "bg-red-100 text-red-700", title: "This event is cancelled", sub: "We sent an email to let everyone know." },
  rejected: { icon: X, cls: "bg-red-100 text-red-700", title: "Booking rejected", sub: "The organizer declined this booking request." },
};

const Row = ({ k, children }) => (
  <>
    <dt className="font-medium text-zinc-900 dark:text-white">{k}</dt>
    <dd className="col-span-2 mb-5 text-zinc-600 dark:text-zinc-400">{children}</dd>
  </>
);

export default function BookingSuccess() {
  const { uid } = useParams();
  const [params] = useSearchParams();
  const qc = useQueryClient();
  const [cancelMode, setCancelMode] = useState(params.get("cancel") === "true");
  const [reason, setReason] = useState("");
  const [allRemaining, setAllRemaining] = useState(false);
  const [busy, setBusy] = useState(false);
  const tz = browserTz();
  const [polls, setPolls] = useState(0);
  const { data, isLoading, error } = useQuery({
    queryKey: ["public-booking", uid], queryFn: () => { setPolls((p) => p + 1); return publicApi("get", `/public/bookings/${uid}`); }, retry: false,
    refetchInterval: (q) => {
      const b = q.state.data?.booking;
      return b?.status === "accepted" && b.location?.type === "google_meet" && !b.location.value && polls < 8 ? 2500 : false;
    },
  });
  const theme = useBrandTheme(data?.user);
  useEffect(() => { if (data && data.booking.status !== "accepted" && data.booking.status !== "pending") setCancelMode(false); }, [data]);
  if (isLoading) return <Spinner />;
  if (error) return <NotFound text="This booking does not exist." />;
  const { booking: b, user, event_type: et } = data;
  const head = b.rescheduled ? { ...HEAD.cancelled, title: "This booking has been rescheduled", sub: "A new time was booked for this event." } : HEAD[b.status];
  const Icon = head.icon;
  const active = (b.status === "accepted" || b.status === "pending") && dayjs(b.end_time).isAfter(dayjs());

  const cancel = async () => {
    setBusy(true);
    try {
      qc.setQueryData(["public-booking", uid], await publicApi("post", `/public/bookings/${uid}/cancel`, { reason, all_remaining: allRemaining }));
      setCancelMode(false);
      toast.success("Booking cancelled");
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <div className={theme.dark ? "dark" : ""} style={theme.style}>
      <div className="min-h-screen bg-zinc-100 px-4 py-12 md:py-20 dark:bg-zinc-950" data-testid="booking-success-page">
        <div className="mx-auto max-w-xl rounded-xl border border-zinc-200 bg-white px-6 py-10 shadow-sm animate-in fade-in zoom-in-95 duration-300 md:px-10 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="text-center">
            <div className={`mx-auto flex h-12 w-12 items-center justify-center rounded-full ${head.cls}`}><Icon className="h-6 w-6" /></div>
            <h1 className="mt-5 font-cal text-2xl text-zinc-900 dark:text-white" data-testid="booking-status-title">{head.title}</h1>
            <p className="mt-2 text-sm text-zinc-500" data-testid="booking-status-subtitle">{typeof head.sub === "function" ? head.sub(user) : head.sub}</p>
          </div>
          <dl className="mt-8 grid grid-cols-3 border-t border-zinc-200 pt-8 text-sm dark:border-zinc-800" data-testid="booking-details">
            <Row k="What">{et?.title || b.title}</Row>
            <Row k="When">
              <span className={b.status === "cancelled" || b.status === "rejected" ? "line-through" : ""} data-testid="booking-when">
                {dayjs(b.start_time).tz(tz).format("dddd, MMMM D, YYYY")}<br />
                {fmtTime(b.start_time, tz, user.time_format)} - {fmtTime(b.end_time, tz, user.time_format)} <span className="text-zinc-400">({tz})</span>
              </span>
            </Row>
            <Row k="Who">
              {(data.hosts?.length > 1 || b.team_id ? data.hosts : [{ name: user.name }]).map((h) => (
                <span key={h.email || h.name} className="block font-medium text-zinc-900 dark:text-white">{h.name} <span className="ml-1 rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] text-zinc-600 dark:bg-zinc-800">Host</span></span>
              ))}
              {!b.team_id && user.email && <span className="block">{user.email}</span>}
              <span className="mt-2 block font-medium text-zinc-900 dark:text-white">{b.attendee.name}</span>
              <span className="block">{b.attendee.email}</span>
              {b.guests?.map((g) => <span key={g} className="block">{g}</span>)}
            </Row>
            {b.location && <Row k="Where">{b.location.value ? ((b.location.type === "link" || b.location.type === "google_meet") && /^https:\/\//.test(b.location.value)
              ? <a href={b.location.value} className="underline" target="_blank" rel="noreferrer" data-testid="booking-meet-link">{b.location.type === "google_meet" ? `Google Meet: ${b.location.value}` : b.location.value}</a>
              : b.location.value) : <span data-testid="booking-location-label">{b.location.label}{b.location.type === "google_meet" && b.status === "accepted" ? (polls < 8 ? " (generating link...)" : " (the host will share the meeting link)") : ""}</span>}</Row>}
            {data.series?.length > 1 && (
              <Row k="Occurrences">
                <ul className="space-y-0.5" data-testid="booking-series-list">
                  {data.series.map((s) => (
                    <li key={s.uid} className={s.status === "cancelled" || s.status === "rejected" ? "line-through text-zinc-400" : ""}>
                      {dayjs(s.start_time).tz(tz).format("ddd, MMM D, YYYY")} · {fmtTime(s.start_time, tz, user.time_format)}
                    </li>
                  ))}
                </ul>
              </Row>
            )}
            {b.notes && <Row k="Additional notes">{b.notes}</Row>}
            {b.responses?.map((r) => <Row key={r.id} k={r.label}><span data-testid={`booking-response-${r.id}`}>{r.value}</span></Row>)}
            {b.cancellation_reason && !b.rescheduled && <Row k="Reason">{b.cancellation_reason}</Row>}
          </dl>
          {active && !cancelMode && (
            <p className="border-t border-zinc-200 pt-6 text-center text-sm text-zinc-600 dark:border-zinc-800 dark:text-zinc-400" data-testid="booking-change-links">
              Need to make a change?{" "}
              <Link to={`${b.book_path || `/${user.username}/${b.event_slug}`}?rescheduleUid=${b.uid}`} className="font-medium text-zinc-900 underline dark:text-white" data-testid="booking-reschedule-link">Reschedule</Link>
              {" or "}
              <button type="button" onClick={() => setCancelMode(true)} className="font-medium text-zinc-900 underline dark:text-white" data-testid="booking-cancel-link">Cancel</button>
            </p>
          )}
          {active && cancelMode && (
            <div className="space-y-3 border-t border-zinc-200 pt-6 dark:border-zinc-800" data-testid="booking-cancel-form">
              <p className="text-sm font-medium text-zinc-900 dark:text-white">Reason for cancellation (optional)</p>
              <Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why are you cancelling?" data-testid="booking-cancel-reason" />
              {b.recurring_id && (
                <label className="flex items-center gap-2 text-sm text-zinc-700 dark:text-zinc-300">
                  <input type="checkbox" checked={allRemaining} onChange={(e) => setAllRemaining(e.target.checked)} data-testid="booking-cancel-all-remaining" />
                  Cancel all remaining occurrences in this series
                </label>
              )}
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setCancelMode(false)} className="rounded-md px-4 py-2 text-sm font-medium text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800" data-testid="booking-cancel-nevermind">Nevermind</button>
                <button type="button" onClick={cancel} disabled={busy} className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60" data-testid="booking-cancel-confirm">Cancel event</button>
              </div>
            </div>
          )}
          {!active && (
            <p className="border-t border-zinc-200 pt-6 text-center text-sm dark:border-zinc-800">
              <Link to={user.team_slug ? `/team/${user.team_slug}` : `/${user.username}`} className="font-medium text-zinc-900 underline dark:text-white" data-testid="booking-back-to-profile">Back to {user.name}'s page</Link>
            </p>
          )}
        </div>
        <PoweredBy />
      </div>
    </div>
  );
}

export function Reschedule() {
  const { uid } = useParams();
  const { data, isLoading, error } = useQuery({ queryKey: ["public-booking", uid], queryFn: () => publicApi("get", `/public/bookings/${uid}`), retry: false });
  if (isLoading) return <Spinner />;
  if (error) return <NotFound text="This booking does not exist." />;
  if (data.booking.status === "cancelled" || data.booking.status === "rejected") return <Navigate to={`/booking/${uid}`} replace />;
  return <Navigate to={`${data.booking.book_path || `/${data.user.username}/${data.booking.event_slug}`}?rescheduleUid=${uid}`} replace />;
}
