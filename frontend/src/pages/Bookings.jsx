import { useState } from "react";
import { NavLink, Navigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Calendar, Check, X, MoreHorizontal, RefreshCw, Ban, MapPin, Users } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useApi, useMe, errMsg } from "@/lib/api";
import { dayjs, fmtTime } from "@/lib/time";

const TABS = [
  { id: "upcoming", label: "Upcoming" },
  { id: "unconfirmed", label: "Unconfirmed" },
  { id: "recurring", label: "Recurring" },
  { id: "past", label: "Past" },
  { id: "cancelled", label: "Cancelled" },
];

const EMPTY = {
  upcoming: "You have no upcoming bookings. As soon as someone books a time with you it will show up here.",
  unconfirmed: "You have no unconfirmed bookings. Bookings that need your confirmation will show up here.",
  recurring: "You have no recurring bookings. Recurring bookings will show up here.",
  past: "You have no past bookings. Your past bookings will show up here.",
  cancelled: "You have no cancelled bookings. Your cancelled bookings will show up here.",
};

function ReasonDialog({ open, onClose, title, desc, cta, danger, onSubmit, testId, series }) {
  const [reason, setReason] = useState("");
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="bg-white" data-testid={testId}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{desc}</DialogDescription>
        </DialogHeader>
        <Textarea rows={3} placeholder="Reason (optional)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`${testId}-reason`} />
        {series && (
          <label className="flex items-center gap-2 text-sm text-zinc-700">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} data-testid={`${testId}-all-remaining`} />
            Cancel all remaining occurrences in this series
          </label>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Close</Button>
          <Button className={danger ? "bg-red-600 hover:bg-red-700" : ""} disabled={busy} data-testid={`${testId}-submit`}
            onClick={async () => { setBusy(true); await onSubmit(reason, all); setBusy(false); }}>{cta}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function BookingRow({ b, tz, fmt, status, onConfirm, onReject, onCancel }) {
  const start = dayjs(b.start_time).tz(tz);
  const isPending = b.status === "pending";
  const active = status === "upcoming" || status === "unconfirmed" || status === "recurring";
  return (
    <li className="flex flex-col gap-4 px-5 py-4 transition-colors hover:bg-zinc-50 sm:flex-row sm:items-start" data-testid={`booking-row-${b.id}`}>
      <div className="w-44 shrink-0">
        <p className="text-sm font-medium text-zinc-900">{start.format("ddd, D MMM")}</p>
        <p className="mt-0.5 text-sm text-zinc-500">{fmtTime(b.start_time, tz, fmt)} - {fmtTime(b.end_time, tz, fmt)}</p>
        {isPending && <span className="mt-2 inline-block rounded bg-amber-50 px-1.5 py-0.5 text-xs font-medium text-amber-700" data-testid="booking-unconfirmed-badge">Unconfirmed</span>}
        {b.status === "rejected" && <span className="mt-2 inline-block rounded bg-red-50 px-1.5 py-0.5 text-xs font-medium text-red-700">Rejected</span>}
        {b.recurring_id && <span className="mt-2 inline-block rounded bg-blue-50 px-1.5 py-0.5 text-xs font-medium text-blue-700" data-testid="booking-recurring-badge">{b.recurring_index + 1} of {b.recurring_count} · {b.recurring_freq}</span>}
        {b.team_id && <span className="ml-1 mt-2 inline-block rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-medium text-zinc-700">Team</span>}
        {b.rescheduled && <span className="mt-2 inline-block rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-medium text-zinc-700">Rescheduled</span>}
      </div>
      <div className="min-w-0 flex-1">
        <p className={`text-sm font-semibold text-zinc-900 ${b.status === "cancelled" || b.status === "rejected" ? "line-through" : ""}`} data-testid="booking-title">{b.title}</p>
        {b.notes && <p className="mt-1 text-sm italic text-zinc-500">"{b.notes}"</p>}
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-zinc-500">
          <span className="flex items-center gap-1"><Users className="h-3.5 w-3.5" />{b.attendee.name} ({b.attendee.email}){b.guests?.length ? ` +${b.guests.length}` : ""}</span>
          {b.location && (/^https:\/\//.test(b.location.value || "")
            ? <a href={b.location.value} target="_blank" rel="noreferrer" className="flex items-center gap-1 underline" data-testid={`booking-location-link-${b.id}`}><MapPin className="h-3.5 w-3.5" />{b.location.type === "google_meet" ? "Join Google Meet" : b.location.value}</a>
            : <span className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{b.location.value || b.location.label}</span>)}
        </div>
        {b.responses?.length > 0 && (
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs" data-testid="booking-responses">
            {b.responses.flatMap((r) => [<dt key={`l${r.id}`} className="text-zinc-500">{r.label}</dt>, <dd key={`v${r.id}`} className="text-zinc-800">{r.value}</dd>])}
          </dl>
        )}
        {b.cancellation_reason && <p className="mt-2 text-xs text-zinc-500">Reason: {b.cancellation_reason}</p>}
      </div>
      {active && (
        <div className="flex shrink-0 items-center gap-2">
          {isPending ? (
            <>
              <Button size="sm" variant="outline" onClick={() => onReject(b)} data-testid={`reject-booking-btn-${b.id}`}><X className="mr-1 h-4 w-4" />Reject</Button>
              <Button size="sm" onClick={() => onConfirm(b)} data-testid={`confirm-booking-btn-${b.id}`}><Check className="mr-1 h-4 w-4" />Confirm</Button>
            </>
          ) : (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="sm" variant="outline" data-testid={`booking-menu-${b.id}`}>Edit <MoreHorizontal className="ml-1 h-4 w-4" /></Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="bg-white">
                <DropdownMenuItem asChild>
                  <a href={`/reschedule/${b.uid}`} target="_blank" rel="noreferrer" data-testid={`reschedule-booking-btn-${b.id}`}><RefreshCw className="mr-2 h-4 w-4" />Reschedule booking</a>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => onCancel(b)} className="text-red-600 focus:text-red-600" data-testid={`cancel-booking-btn-${b.id}`}><Ban className="mr-2 h-4 w-4" />Cancel event</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
      )}
    </li>
  );
}

export default function Bookings() {
  const { status } = useParams();
  const api = useApi();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const valid = TABS.some((t) => t.id === status);
  const { data, isLoading } = useQuery({ queryKey: ["bookings", status], queryFn: () => api("get", `/bookings?status=${status}`), enabled: valid });
  const [reject, setReject] = useState(null);
  const [cancel, setCancel] = useState(null);
  if (!valid) return <Navigate to="/bookings/upcoming" replace />;
  const refresh = () => qc.invalidateQueries({ queryKey: ["bookings"] });

  const act = async (fn, msg) => {
    try { await fn(); toast.success(msg); refresh(); } catch (e) { toast.error(errMsg(e)); }
  };

  return (
    <Shell title="Bookings" subtitle="See upcoming and past events booked through your event type links.">
      <div className="mb-6 flex gap-1 overflow-x-auto border-b border-zinc-200" data-testid="bookings-tabs">
        {TABS.map((t) => (
          <NavLink key={t.id} to={`/bookings/${t.id}`} data-testid={`tab-${t.id}`}
            className={({ isActive }) => `-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors ${isActive ? "border-zinc-900 text-zinc-900" : "border-transparent text-zinc-500 hover:text-zinc-900"}`}>
            {t.label}
          </NavLink>
        ))}
      </div>
      {isLoading ? <Spinner /> : data.length === 0 ? (
        <div className="flex flex-col items-center rounded-xl border border-dashed border-zinc-300 px-6 py-16 text-center" data-testid="bookings-empty">
          <div className="mb-4 rounded-full bg-zinc-100 p-4"><Calendar className="h-6 w-6 text-zinc-600" /></div>
          <h2 className="font-cal text-lg">No {status} bookings</h2>
          <p className="mt-1 max-w-sm text-sm text-zinc-500">{EMPTY[status]}</p>
        </div>
      ) : (
        <ul className="divide-y divide-zinc-200 overflow-hidden rounded-xl border border-zinc-200 bg-white" data-testid="bookings-list">
          {data.map((b) => (
            <BookingRow key={b.id} b={b} tz={me.timezone} fmt={me.time_format} status={status}
              onConfirm={(x) => act(() => api("post", `/bookings/${x.id}/confirm`), "Booking confirmed")}
              onReject={setReject} onCancel={setCancel} />
          ))}
        </ul>
      )}
      {reject && (
        <ReasonDialog open onClose={() => setReject(null)} title="Reject the booking request?" testId="reject-dialog"
          desc="Are you sure you want to reject the booking? We'll let the person who tried to book know." cta="Reject the booking" danger
          onSubmit={(reason) => act(() => api("post", `/bookings/${reject.id}/reject`, { reason }), "Booking rejected").then(() => setReject(null))} />
      )}
      {cancel && (
        <ReasonDialog open onClose={() => setCancel(null)} title="Cancel this event?" testId="cancel-dialog" series={!!cancel.recurring_id}
          desc="The attendee will be notified by email that the event was cancelled." cta="Cancel event" danger
          onSubmit={(reason, all_remaining) => act(() => api("post", `/bookings/${cancel.id}/cancel`, { reason, all_remaining }), "Booking cancelled").then(() => setCancel(null))} />
      )}
    </Shell>
  );
}
