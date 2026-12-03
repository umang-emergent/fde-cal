import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Clock, MapPin, ArrowLeft, Video, Phone, Info, Loader2, Repeat } from "lucide-react";
import MonthCalendar from "@/components/MonthCalendar";
import TimezoneSelect from "@/components/TimezoneSelect";
import { Spinner } from "@/components/Protected";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { publicApi, errMsg } from "@/lib/api";
import { browserTz, dayjs, fmtTime, minutesLabel } from "@/lib/time";
import { Avatar, NotFound, PoweredBy, useBrandTheme } from "@/pages/PublicProfile";

const LOC_ICON = { link: Video, google_meet: Video, phone: Phone, attendee_phone: Phone };
const LOC_LABEL = { in_person: "In Person", link: "Link meeting", phone: "Phone call", attendee_phone: "Phone call (we call you)", attendee_in_person: "In Person (your address)", google_meet: "Google Meet" };

function EventInfo({ user, et, tz, setTz, slot, rescheduleFrom, hosts }) {
  return (
    <div className="space-y-4 p-6 md:border-r md:border-zinc-200 dark:md:border-zinc-800" data-testid="booking-event-info">
      {hosts?.length ? (
        <div className="flex -space-x-2">{hosts.map((h, i) => <div key={i} className="rounded-full ring-2 ring-white dark:ring-zinc-900"><Avatar user={h} size="h-8 w-8 text-xs" /></div>)}</div>
      ) : <Avatar user={user} size="h-8 w-8 text-xs" />}
      <p className="text-sm font-medium text-zinc-500 dark:text-zinc-400" data-testid="booking-host-name">{user.name}</p>
      <h1 className="font-cal text-2xl text-zinc-900 dark:text-white" data-testid="booking-event-title">{et.title}</h1>
      {rescheduleFrom && (
        <div className="rounded-md bg-zinc-100 p-3 text-xs text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300" data-testid="reschedule-former-time">
          <p className="font-medium">Former time</p>
          <p className="line-through">{dayjs(rescheduleFrom.start_time).tz(tz).format("ddd, MMM D, h:mma")}</p>
        </div>
      )}
      {slot && <p className="text-sm font-medium text-zinc-900 dark:text-white" data-testid="booking-selected-slot">{dayjs(slot).tz(tz).format("dddd, MMMM D, YYYY")}<br />{fmtTime(slot, tz)} - {fmtTime(dayjs(slot).add(et.length, "minute").toISOString(), tz)}</p>}
      {et.description && <p className="whitespace-pre-line text-sm text-zinc-600 dark:text-zinc-400">{et.description}</p>}
      <div className="space-y-2.5 text-sm text-zinc-700 dark:text-zinc-300">
        <p className="flex items-center gap-2"><Clock className="h-4 w-4 text-zinc-500" />{minutesLabel(et.length)}</p>
        {et.locations?.map((l, i) => {
          const Icon = LOC_ICON[l.type] || MapPin;
          return <p key={i} className="flex items-center gap-2"><Icon className="h-4 w-4 text-zinc-500" />{l.type === "in_person" && l.value ? l.value : LOC_LABEL[l.type]}</p>;
        })}
        {et.recurring?.enabled && <p className="flex items-center gap-2"><Repeat className="h-4 w-4 text-zinc-500" />Repeats {et.recurring.freq === "biweekly" ? "every 2 weeks" : et.recurring.freq === "monthly" ? "every month" : "every week"}</p>}
        {et.requires_confirmation && <p className="flex items-center gap-2"><Info className="h-4 w-4 text-zinc-500" />Requires confirmation</p>}
        <div className="-ml-1"><TimezoneSelect value={tz} onChange={setTz} compact testId="booking-timezone-select" /></div>
      </div>
    </div>
  );
}

function Slots({ date, slots, tz, fmt, setFmt, onPick }) {
  return (
    <div className="flex flex-col p-6 md:max-h-[560px]" data-testid="booking-slots-column">
      <div className="mb-4 flex items-center justify-between">
        <p className="text-sm font-semibold text-zinc-900 dark:text-white" data-testid="booking-slots-date">
          {date ? <>{dayjs(date).format("ddd")} <span className="text-zinc-500">{dayjs(date).format("DD")}</span></> : "Pick a date"}
        </p>
        <div className="flex rounded-md border border-zinc-200 p-0.5 text-xs dark:border-zinc-700">
          {[12, 24].map((f) => (
            <button key={f} type="button" onClick={() => setFmt(f)} data-testid={`time-format-${f}h`}
              className={`rounded px-2 py-0.5 ${fmt === f ? "bg-zinc-100 font-medium text-zinc-900 dark:bg-zinc-700 dark:text-white" : "text-zinc-500"}`}>{f}h</button>
          ))}
        </div>
      </div>
      <div className="space-y-2 overflow-y-auto pr-1">
        {date && slots.length === 0 && <p className="text-sm text-zinc-500">No available times.</p>}
        {slots.map((s) => (
          <button key={s} type="button" onClick={() => onPick(s)} data-testid={`time-slot-${dayjs(s).tz(tz).format("HHmm")}`}
            className="flex w-full items-center justify-center gap-2 rounded-md border border-zinc-200 bg-white py-2.5 text-sm font-medium text-zinc-900 transition-colors hover:border-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-white dark:hover:border-white">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            {fmtTime(s, tz, fmt)}
          </button>
        ))}
      </div>
    </div>
  );
}

function CustomField({ q, value, onChange }) {
  const id = `bf-${q.id}`;
  const tid = `booking-field-input-${q.id}`;
  if (q.type === "checkbox") return (
    <label className="flex items-start gap-2 text-sm text-zinc-700 dark:text-zinc-300">
      <input type="checkbox" className="mt-0.5" checked={!!value} required={q.required} onChange={(e) => onChange(e.target.checked)} data-testid={tid} />
      {q.label}{q.required && " *"}
    </label>
  );
  return (
    <div>
      <Label htmlFor={id}>{q.label}{q.required && " *"}</Label>
      {q.type === "select" ? (
        <select id={id} required={q.required} value={value || ""} onChange={(e) => onChange(e.target.value)} data-testid={tid}
          className="mt-1.5 h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm dark:border-zinc-700 dark:bg-zinc-900">
          <option value="">Select...</option>
          {q.options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : q.type === "textarea" ? (
        <Textarea id={id} rows={3} required={q.required} className="mt-1.5" value={value || ""} onChange={(e) => onChange(e.target.value)} data-testid={tid} />
      ) : (
        <Input id={id} type={q.type === "phone" ? "tel" : "text"} required={q.required} className="mt-1.5" value={value || ""} onChange={(e) => onChange(e.target.value)} data-testid={tid} />
      )}
    </div>
  );
}

function BookingForm({ et, onBack, onSubmit, busy, prefill, rescheduling }) {
  const [f, setF] = useState({ name: prefill?.name || "", email: prefill?.email || "", notes: "", location_index: 0, location_value: "", guests: "", responses: {}, recurring_count: et.recurring?.enabled && !rescheduling ? et.recurring.max_count : 1 });
  const locs = et.locations || [];
  const cur = locs[f.location_index];
  return (
    <form className="space-y-4 p-6" data-testid="booking-form"
      onSubmit={(e) => { e.preventDefault(); onSubmit({ ...f, guests: f.guests.split(",").map((g) => g.trim()).filter(Boolean) }); }}>
      <div><Label htmlFor="b-name">Your name *</Label><Input id="b-name" required className="mt-1.5" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="booking-name-input" /></div>
      <div><Label htmlFor="b-email">Email address *</Label><Input id="b-email" type="email" required className="mt-1.5" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} data-testid="booking-email-input" /></div>
      {locs.length > 1 && (
        <div>
          <Label>Location</Label>
          <div className="mt-2 space-y-2">
            {locs.map((l, i) => (
              <label key={i} className="flex items-center gap-2 text-sm text-zinc-700 dark:text-zinc-300">
                <input type="radio" name="loc" checked={f.location_index === i} onChange={() => setF({ ...f, location_index: i, location_value: "" })} data-testid={`booking-location-option-${i}`} />
                {l.type === "in_person" && l.value ? l.value : LOC_LABEL[l.type]}
              </label>
            ))}
          </div>
        </div>
      )}
      {cur?.type === "attendee_phone" && <div><Label>Phone number *</Label><Input required type="tel" className="mt-1.5" value={f.location_value} onChange={(e) => setF({ ...f, location_value: e.target.value })} data-testid="booking-phone-input" /></div>}
      {cur?.type === "attendee_in_person" && <div><Label>Address *</Label><Input required className="mt-1.5" value={f.location_value} onChange={(e) => setF({ ...f, location_value: e.target.value })} data-testid="booking-address-input" /></div>}
      <div><Label htmlFor="b-notes">Additional notes</Label><Textarea id="b-notes" rows={3} className="mt-1.5" placeholder="Please share anything that will help prepare for our meeting." value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} data-testid="booking-notes-input" /></div>
      {(et.booking_fields || []).map((q) => (
        <CustomField key={q.id} q={q} value={f.responses[q.id]} onChange={(v) => setF({ ...f, responses: { ...f.responses, [q.id]: v } })} />
      ))}
      {et.recurring?.enabled && !rescheduling && (
        <div className="flex items-center gap-2 text-sm text-zinc-700 dark:text-zinc-300" data-testid="booking-recurring-control">
          <Repeat className="h-4 w-4 text-zinc-500" /> Repeats for
          <Input type="number" min={1} max={et.recurring.max_count} className="w-20" value={f.recurring_count} data-testid="booking-recurring-count"
            onChange={(e) => setF({ ...f, recurring_count: Math.max(1, Math.min(et.recurring.max_count, Number(e.target.value) || 1)) })} />
          occurrences (max {et.recurring.max_count})
        </div>
      )}
      {!et.disable_guests && <div><Label htmlFor="b-guests">Add guests</Label><Input id="b-guests" className="mt-1.5" placeholder="guest@example.com, another@example.com" value={f.guests} onChange={(e) => setF({ ...f, guests: e.target.value })} data-testid="booking-guests-input" /></div>}
      <p className="text-xs text-zinc-500">By proceeding, you agree to the booking terms of this page.</p>
      <div className="flex justify-end gap-2 pt-2">
        <button type="button" onClick={onBack} className="rounded-md px-4 py-2 text-sm font-medium text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800" data-testid="booking-back-button">Back</button>
        <button type="submit" disabled={busy} className="flex items-center gap-2 rounded-md bg-brand px-4 py-2 text-sm font-medium text-brand-fg transition-opacity hover:opacity-90 disabled:opacity-60" data-testid="booking-submit-button">
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          {et.requires_confirmation ? "Request booking" : "Confirm"}
        </button>
      </div>
    </form>
  );
}

export default function BookingPage() {
  const { username, slug, teamSlug } = useParams();
  const owner = teamSlug ? `team=${teamSlug}` : `username=${username}`;
  const etUrl = teamSlug ? `/public/teams/${teamSlug}/event-types/${slug}` : `/public/users/${username}/event-types/${slug}`;
  const [params] = useSearchParams();
  const rescheduleUid = params.get("rescheduleUid");
  const nav = useNavigate();
  const [tz, setTz] = useState(browserTz());
  const [month, setMonth] = useState(() => dayjs().tz(browserTz()).startOf("month"));
  const [date, setDate] = useState(null);
  const [slot, setSlot] = useState(null);
  const [fmt, setFmt] = useState(null);
  const [busy, setBusy] = useState(false);

  const { data, isLoading, error } = useQuery({ queryKey: ["public-et", etUrl], queryFn: () => publicApi("get", etUrl), retry: false });
  const { data: old } = useQuery({ queryKey: ["public-booking", rescheduleUid], queryFn: () => publicApi("get", `/public/bookings/${rescheduleUid}`), enabled: !!rescheduleUid, retry: false });
  const range = useMemo(() => {
    const now = dayjs();
    const s = month.isBefore(now) ? now : month;
    return { start: s.toISOString(), end: month.add(1, "month").toISOString() };
  }, [month]);
  const { data: slotData, isFetching } = useQuery({
    queryKey: ["slots", owner, slug, range.start, range.end, rescheduleUid],
    queryFn: () => publicApi("get", `/public/slots?${owner}&slug=${slug}&start=${encodeURIComponent(range.start)}&end=${encodeURIComponent(range.end)}${rescheduleUid ? `&reschedule_uid=${rescheduleUid}` : ""}`),
    enabled: !!data,
  });
  const theme = useBrandTheme(data?.user);
  const byDay = useMemo(() => {
    const m = new Map();
    (slotData?.slots || []).forEach((s) => {
      const k = dayjs(s).tz(tz).format("YYYY-MM-DD");
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(s);
    });
    return m;
  }, [slotData, tz]);

  useEffect(() => { setMonth((m) => dayjs.tz(m.format("YYYY-MM-01"), tz)); }, [tz]);
  useEffect(() => {
    if ((!date || !byDay.has(date)) && byDay.size) setDate([...byDay.keys()][0]);
  }, [byDay]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <Spinner />;
  if (error) return <NotFound text="This booking page does not exist." />;
  const { user, event_type: et } = data;
  const timeFmt = fmt || user.time_format || 12;

  const submit = async (f) => {
    setBusy(true);
    try {
      const b = await publicApi("post", "/public/bookings", { ...(teamSlug ? { team: teamSlug } : { username }), slug, start: slot, timezone: tz, reschedule_uid: rescheduleUid || null, ...f });
      nav(`/booking/${b.uid}`);
    } catch (e) {
      toast.error(errMsg(e, "Could not book this time"));
      setBusy(false);
    }
  };

  return (
    <div className={theme.dark ? "dark" : ""} style={theme.style}>
      <div className="min-h-screen bg-zinc-100 px-3 py-6 md:py-16 dark:bg-zinc-950" data-testid="booking-page">
        <div className={`mx-auto overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-sm transition-[max-width] duration-300 dark:border-zinc-800 dark:bg-zinc-900 ${slot ? "max-w-3xl" : "max-w-5xl"}`}>
          <div className={`grid grid-cols-1 ${slot ? "md:grid-cols-[1fr_1.4fr]" : "md:grid-cols-[1fr_1.5fr_0.9fr]"}`}>
            <EventInfo user={user} et={et} tz={tz} setTz={setTz} slot={slot} rescheduleFrom={old?.booking} hosts={data.hosts} />
            {slot ? (
              <div className="border-t border-zinc-200 md:border-t-0 dark:border-zinc-800">
                <button type="button" onClick={() => setSlot(null)} className="ml-6 mt-6 flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-900 dark:hover:text-white"><ArrowLeft className="h-4 w-4" /> Change time</button>
                <BookingForm et={et} busy={busy} onBack={() => setSlot(null)} onSubmit={submit} prefill={old?.booking?.attendee} rescheduling={!!rescheduleUid} />
              </div>
            ) : (
              <>
                <div className="border-t border-zinc-200 p-6 md:border-r md:border-t-0 dark:border-zinc-800">
                  <MonthCalendar month={month} onMonthChange={(m) => { setMonth(m); setDate(null); }} available={new Set(byDay.keys())} selected={date}
                    onSelect={setDate} weekStart={user.week_start} tz={tz} loading={isFetching} />
                </div>
                <div className="border-t border-zinc-200 md:border-t-0 dark:border-zinc-800">
                  <Slots date={date} slots={byDay.get(date) || []} tz={tz} fmt={timeFmt} setFmt={setFmt} onPick={setSlot} />
                </div>
              </>
            )}
          </div>
        </div>
        <PoweredBy />
      </div>
    </div>
  );
}
