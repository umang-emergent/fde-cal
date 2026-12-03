import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ExternalLink, Link2, Trash2, Plus, X, Link as LinkIcon, Clock, Shield, Settings2, MapPin, MessageSquare, Repeat, Zap, Video } from "lucide-react";
import { BookingFieldsTab, RecurringTab, WorkflowsTab, TeamHostsTab } from "@/components/EventExtras";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { useApi, useMe, errMsg, publicUrl } from "@/lib/api";
import { scheduleSummary } from "@/lib/time";

export const LOCATION_TYPES = {
  in_person: { label: "In Person (Organizer Address)", placeholder: "Enter address or place", host: true },
  link: { label: "Link meeting", placeholder: "https://meet.example.com/your-room", host: true },
  phone: { label: "Organizer Phone Number", placeholder: "+1 555 000 0000", host: true },
  attendee_phone: { label: "Attendee Phone Number", host: false },
  attendee_in_person: { label: "In Person (Attendee Address)", host: false },
  google_meet: { label: "Google Meet", host: false, auto: true },
};

const TABS = [
  { id: "setup", label: "Event Setup", sub: "Title, description, duration", icon: LinkIcon },
  { id: "availability", label: "Availability", sub: "Working hours", icon: Clock },
  { id: "limits", label: "Limits", sub: "How often you can be booked", icon: Shield },
  { id: "questions", label: "Booking Questions", sub: "Custom form fields", icon: MessageSquare },
  { id: "recurring", label: "Recurring", sub: "Set up a repeating schedule", icon: Repeat },
  { id: "workflows", label: "Workflows", sub: "Reminders and follow-ups", icon: Zap },
  { id: "advanced", label: "Advanced", sub: "Confirmation, visibility", icon: Settings2 },
];

const BUFFERS = [0, 5, 10, 15, 20, 30, 45, 60, 90, 120];
const INTERVALS = [0, 5, 10, 15, 20, 30, 45, 60, 75, 90, 105, 120];

const Field = ({ label, hint, children }) => (
  <div>
    <Label className="text-sm font-medium text-zinc-800">{label}</Label>
    <div className="mt-1.5">{children}</div>
    {hint && <p className="mt-1.5 text-xs text-zinc-500">{hint}</p>}
  </div>
);

const NativeSelect = ({ value, onChange, children, testId }) => (
  <select value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
    className="h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm hover:border-zinc-400 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
    {children}
  </select>
);

const ToggleRow = ({ title, desc, checked, onChange, testId }) => (
  <div className="flex items-start justify-between gap-6 rounded-lg border border-zinc-200 p-5">
    <div>
      <p className="text-sm font-semibold text-zinc-900">{title}</p>
      <p className="mt-1 text-sm text-zinc-500">{desc}</p>
    </div>
    <Switch checked={checked} onCheckedChange={onChange} data-testid={testId} />
  </div>
);

function Locations({ value, onChange }) {
  const api = useApi();
  const { data: gcal } = useQuery({ queryKey: ["gcal-status"], queryFn: () => api("get", "/integrations/google/status") });
  const meetOk = !!gcal?.connected;
  const set = (i, patch) => onChange(value.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  return (
    <div className="space-y-3" data-testid="locations-editor">
      {value.map((l, i) => (
        <div key={i} className="flex flex-col gap-2 rounded-lg border border-zinc-200 p-3 sm:flex-row sm:items-center">
          <MapPin className="hidden h-4 w-4 text-zinc-400 sm:block" />
          <div className="sm:w-64">
            <NativeSelect value={l.type} onChange={(v) => set(i, { type: v, value: "" })} testId={`location-type-${i}`}>
              {Object.entries(LOCATION_TYPES).filter(([k]) => k !== "google_meet" || meetOk || l.type === k).map(([k, t]) => <option key={k} value={k}>{t.label}</option>)}
            </NativeSelect>
          </div>
          {LOCATION_TYPES[l.type].host ? (
            <Input className="flex-1" placeholder={LOCATION_TYPES[l.type].placeholder} value={l.value} data-testid={`location-value-${i}`}
              onChange={(e) => set(i, { value: e.target.value })} />
          ) : LOCATION_TYPES[l.type].auto ? (
            <span className="flex-1 text-xs text-zinc-500" data-testid={`location-meet-note-${i}`}>{meetOk ? "A Google Meet link is created for every confirmed booking" : "Connect Google Calendar on the Apps page to generate Meet links"}</span>
          ) : <span className="flex-1 text-xs text-zinc-500">Asked from the attendee when booking</span>}
          <button type="button" onClick={() => onChange(value.filter((_, j) => j !== i))} className="self-end rounded p-1.5 text-zinc-500 hover:bg-zinc-100 sm:self-auto" data-testid={`location-remove-${i}`}>
            <X className="h-4 w-4" />
          </button>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={() => onChange([...value, { type: "link", value: "" }])} data-testid="add-location-button">
        <Plus className="mr-1.5 h-4 w-4" />Add a location
      </Button>
      {meetOk && !value.some((l) => l.type === "google_meet") && (
        <Button type="button" variant="outline" size="sm" className="ml-2" onClick={() => onChange([...value, { type: "google_meet", value: "" }])} data-testid="add-google-meet-button">
          <Video className="mr-1.5 h-4 w-4" />Add Google Meet
        </Button>
      )}
    </div>
  );
}

function SetupTab({ f, set, username }) {
  return (
    <div className="space-y-6">
      <Field label="Title"><Input value={f.title} onChange={(e) => set({ title: e.target.value })} data-testid="et-title-input" /></Field>
      <Field label="Description"><Textarea rows={4} value={f.description} placeholder="A quick video meeting." onChange={(e) => set({ description: e.target.value })} data-testid="et-description-input" /></Field>
      <Field label="URL">
        <div className="flex rounded-md border border-zinc-300">
          <span className="flex max-w-[45%] items-center truncate whitespace-nowrap border-r border-zinc-200 bg-zinc-50 px-3 text-sm text-zinc-500">{window.location.host}/{username}/</span>
          <input className="h-9 w-full rounded-r-md px-3 text-sm outline-none" value={f.slug} data-testid="et-slug-input"
            onChange={(e) => set({ slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} />
        </div>
      </Field>
      <Field label="Duration">
        <div className="flex w-48 items-center rounded-md border border-zinc-300">
          <input type="number" min={1} max={1440} className="h-9 w-full rounded-l-md px-3 text-sm outline-none" value={f.length} data-testid="et-length-input"
            onChange={(e) => set({ length: e.target.value })} />
          <span className="px-3 text-sm text-zinc-500">Minutes</span>
        </div>
      </Field>
      <Field label="Location" hint="If you add more than one location, attendees choose one when booking.">
        <Locations value={f.locations} onChange={(locations) => set({ locations })} />
      </Field>
    </div>
  );
}

function AvailabilityTab({ f, set, schedules, me }) {
  const selected = schedules.find((s) => s.id === f.schedule_id) || schedules.find((s) => s.is_default);
  return (
    <div className="space-y-6">
      <Field label="Availability">
        <NativeSelect value={f.schedule_id || ""} onChange={(v) => set({ schedule_id: v || null })} testId="et-schedule-select">
          <option value="">Default schedule{schedules.find((s) => s.is_default) ? ` (${schedules.find((s) => s.is_default).name})` : ""}</option>
          {schedules.map((s) => <option key={s.id} value={s.id}>{s.name}{s.is_default ? " (Default)" : ""}</option>)}
        </NativeSelect>
      </Field>
      {selected && (
        <div className="rounded-lg border border-zinc-200 p-5" data-testid="et-schedule-summary">
          <p className="mb-3 text-sm font-semibold">{selected.name}</p>
          {scheduleSummary(selected.availability, me.time_format).map((l) => <p key={l} className="text-sm text-zinc-600">{l}</p>)}
          <p className="mt-3 text-xs text-zinc-500">{selected.timezone}</p>
        </div>
      )}
    </div>
  );
}

function LimitsTab({ f, set }) {
  const unit = f.minimum_notice % 1440 === 0 && f.minimum_notice >= 1440 ? "days" : f.minimum_notice % 60 === 0 && f.minimum_notice >= 60 ? "hours" : "minutes";
  const mult = { minutes: 1, hours: 60, days: 1440 };
  const [noticeUnit, setNoticeUnit] = useState(unit);
  return (
    <div className="space-y-6">
      <div className="grid gap-6 sm:grid-cols-2">
        <Field label="Before event">
          <NativeSelect value={f.before_buffer} onChange={(v) => set({ before_buffer: Number(v) })} testId="et-before-buffer">
            {BUFFERS.map((b) => <option key={b} value={b}>{b ? `${b} minutes` : "No buffer time"}</option>)}
          </NativeSelect>
        </Field>
        <Field label="After event">
          <NativeSelect value={f.after_buffer} onChange={(v) => set({ after_buffer: Number(v) })} testId="et-after-buffer">
            {BUFFERS.map((b) => <option key={b} value={b}>{b ? `${b} minutes` : "No buffer time"}</option>)}
          </NativeSelect>
        </Field>
        <Field label="Minimum notice">
          <div className="flex gap-2">
            <Input type="number" min={0} value={Math.round(f.minimum_notice / mult[noticeUnit])} data-testid="et-minimum-notice"
              onChange={(e) => set({ minimum_notice: Number(e.target.value || 0) * mult[noticeUnit] })} />
            <NativeSelect value={noticeUnit} onChange={(u) => { setNoticeUnit(u); set({ minimum_notice: Math.round(f.minimum_notice / mult[noticeUnit]) * mult[u] }); }} testId="et-minimum-notice-unit">
              <option value="minutes">Minutes</option><option value="hours">Hours</option><option value="days">Days</option>
            </NativeSelect>
          </div>
        </Field>
        <Field label="Time-slot intervals">
          <NativeSelect value={f.slot_interval} onChange={(v) => set({ slot_interval: Number(v) })} testId="et-slot-interval">
            {INTERVALS.map((b) => <option key={b} value={b}>{b ? `${b} minutes` : "Use event length (default)"}</option>)}
          </NativeSelect>
        </Field>
      </div>
      <ToggleRow title="Limit future bookings" desc="Limit how far in the future this event can be booked" checked={f.period_days > 0}
        onChange={(c) => set({ period_days: c ? 30 : 0 })} testId="et-limit-future-toggle" />
      {f.period_days > 0 && (
        <div className="flex items-center gap-2 text-sm text-zinc-700">
          <Input type="number" min={1} className="w-24" value={f.period_days} onChange={(e) => set({ period_days: Number(e.target.value || 1) })} data-testid="et-period-days" />
          calendar days into the future
        </div>
      )}
    </div>
  );
}

function AdvancedTab({ f, set }) {
  return (
    <div className="space-y-4">
      <ToggleRow title="Requires confirmation" desc="The booking needs to be manually confirmed before it is pushed to your calendar."
        checked={f.requires_confirmation} onChange={(c) => set({ requires_confirmation: c })} testId="et-requires-confirmation" />
      <ToggleRow title="Hide from profile" desc="Hide this event type from your public profile page. It can still be booked with a direct link."
        checked={f.hidden} onChange={(c) => set({ hidden: c })} testId="et-hidden-toggle" />
      <ToggleRow title="Disable guests" desc="Disable adding additional guests while booking."
        checked={f.disable_guests} onChange={(c) => set({ disable_guests: c })} testId="et-disable-guests" />
    </div>
  );
}

export default function EventTypeDetail() {
  const { id } = useParams();
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const { data: et, isLoading, error } = useQuery({ queryKey: ["event-type", id], queryFn: () => api("get", `/event-types/${id}`) });
  const { data: schedules = [] } = useQuery({ queryKey: ["schedules"], queryFn: () => api("get", "/schedules") });
  const { data: team } = useQuery({ queryKey: ["team", et?.team_id], queryFn: () => api("get", `/teams/${et.team_id}`), enabled: !!et?.team_id });
  const [f, setF] = useState(null);
  const [tab, setTab] = useState("setup");
  const [saving, setSaving] = useState(false);
  const [del, setDel] = useState(false);

  useEffect(() => { if (et) setF({ ...et, locations: et.locations || [] }); }, [et]);
  const set = (patch) => setF((p) => ({ ...p, ...patch }));

  if (error) return <Shell title="Event type" backTo="/event-types"><p className="text-sm text-zinc-500">Event type not found.</p></Shell>;
  if (isLoading || !f) return <Shell title="Event type" backTo="/event-types"><Spinner /></Shell>;

  const save = async () => {
    const bad = (f.booking_fields || []).find((q) => !q.label.trim() || (q.type === "select" && !(q.options || []).filter(Boolean).length));
    if (bad) return toast.error(!bad.label.trim() ? "Every booking question needs a label" : `Add at least one option for "${bad.label}"`);
    setSaving(true);
    try {
      const body = { title: f.title, slug: f.slug, description: f.description, length: Number(f.length), locations: f.locations,
        hidden: f.hidden, requires_confirmation: f.requires_confirmation, before_buffer: f.before_buffer, after_buffer: f.after_buffer,
        minimum_notice: f.minimum_notice, slot_interval: f.slot_interval, period_days: f.period_days, schedule_id: f.schedule_id || null,
        disable_guests: f.disable_guests, booking_fields: (f.booking_fields || []).map((q) => ({ ...q, options: (q.options || []).filter(Boolean) })),
        recurring: f.recurring, workflows: f.workflows,
        ...(f.team_id ? { scheduling_type: f.scheduling_type, host_ids: f.host_ids || [] } : {}) };
      const updated = await api("patch", `/event-types/${id}`, body);
      qc.setQueryData(["event-type", id], updated);
      qc.invalidateQueries({ queryKey: ["event-types"] });
      toast.success("Event type updated successfully");
    } catch (e) { toast.error(errMsg(e)); } finally { setSaving(false); }
  };
  const remove = async () => {
    try { await api("delete", `/event-types/${id}`); qc.invalidateQueries({ queryKey: ["event-types"] }); toast.success("Event type deleted successfully"); nav(et.team_id ? `/teams/${et.team_id}` : "/event-types"); }
    catch (e) { toast.error(errMsg(e)); }
  };
  const path = et.team_id ? `/team/${team?.slug || ""}/${et.slug}` : `/${me.username}/${et.slug}`;

  return (
    <Shell title={et.title} subtitle={path} backTo={et.team_id ? `/teams/${et.team_id}` : "/event-types"}
      actions={<>
        <div className="mr-1 hidden items-center gap-2 text-sm text-zinc-600 sm:flex">
          Hidden <Switch checked={f.hidden} onCheckedChange={(c) => set({ hidden: c })} data-testid="et-header-hidden-toggle" />
        </div>
        <div className="flex overflow-hidden rounded-md border border-zinc-200">
          <a href={path} target="_blank" rel="noreferrer" className="p-2 text-zinc-600 hover:bg-zinc-100" data-testid="et-preview-button"><ExternalLink className="h-4 w-4" /></a>
          <button type="button" className="p-2 text-zinc-600 hover:bg-zinc-100" data-testid="et-copy-link-button"
            onClick={() => { navigator.clipboard?.writeText(publicUrl(path)); toast.success("Link copied!"); }}><Link2 className="h-4 w-4" /></button>
          <button type="button" className="p-2 text-zinc-600 hover:bg-zinc-100 hover:text-red-600" onClick={() => setDel(true)} data-testid="et-delete-button"><Trash2 className="h-4 w-4" /></button>
        </div>
        <Button onClick={save} disabled={saving} data-testid="et-save-button">{saving ? "Saving..." : "Save"}</Button>
      </>}>
      <div className="flex flex-col gap-8 lg:flex-row">
        <nav className="flex shrink-0 gap-1 overflow-x-auto lg:w-56 lg:flex-col" data-testid="et-tabs">
          {TABS.map(({ id: t, label: l, sub: sb, icon: Icon }) => ({ t, Icon, label: t === "availability" && f.team_id ? "Assignment & Hosts" : l, sub: t === "availability" && f.team_id ? "Round robin or collective" : sb })).map(({ t, label, sub, Icon }) => (
            <button key={t} type="button" onClick={() => setTab(t)} data-testid={`et-tab-${t}`}
              className={`flex items-start gap-3 rounded-md px-3 py-2.5 text-left transition-colors ${tab === t ? "bg-zinc-100" : "hover:bg-zinc-50"}`}>
              <Icon className={`mt-0.5 h-4 w-4 ${tab === t ? "text-zinc-900" : "text-zinc-500"}`} />
              <span>
                <span className="block whitespace-nowrap text-sm font-medium text-zinc-900">{label}</span>
                <span className="hidden text-xs text-zinc-500 lg:block">{sub}</span>
              </span>
            </button>
          ))}
        </nav>
        <section className="min-w-0 flex-1 rounded-xl border border-zinc-200 bg-white p-6 md:p-8">
          {tab === "setup" && <SetupTab f={f} set={set} username={et.team_id ? `team/${team?.slug || ""}` : me.username} />}
          {tab === "availability" && (f.team_id ? <TeamHostsTab f={f} set={set} /> : <AvailabilityTab f={f} set={set} schedules={schedules} me={me} />)}
          {tab === "questions" && <BookingFieldsTab f={f} set={set} />}
          {tab === "recurring" && <RecurringTab f={f} set={set} />}
          {tab === "workflows" && <WorkflowsTab f={f} set={set} />}
          {tab === "limits" && <LimitsTab f={f} set={set} />}
          {tab === "advanced" && <AdvancedTab f={f} set={set} />}
        </section>
      </div>
      <AlertDialog open={del} onOpenChange={setDel}>
        <AlertDialogContent className="bg-white">
          <AlertDialogHeader>
            <AlertDialogTitle>Delete event type?</AlertDialogTitle>
            <AlertDialogDescription>Anyone who you've shared this link with will no longer be able to book using it.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={remove} className="bg-red-600 hover:bg-red-700" data-testid="et-confirm-delete">Yes, delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Shell>
  );
}
