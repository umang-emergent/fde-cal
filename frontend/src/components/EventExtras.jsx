import { useQuery } from "@tanstack/react-query";
import { Plus, Trash2, ChevronUp, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { toast } from "sonner";
import { useApi } from "@/lib/api";

const sel = "h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm hover:border-zinc-400 focus:outline-none";
const FIELD_TYPES = { text: "Short text", textarea: "Long text", phone: "Phone", select: "Dropdown", checkbox: "Checkbox" };

const ToggleCard = ({ title, desc, checked, onChange, testId, children }) => (
  <div className="rounded-lg border border-zinc-200 p-5">
    <div className="flex items-start justify-between gap-6">
      <div>
        <p className="text-sm font-semibold text-zinc-900">{title}</p>
        <p className="mt-1 text-sm text-zinc-500">{desc}</p>
      </div>
      <Switch checked={checked} onCheckedChange={onChange} data-testid={testId} />
    </div>
    {checked && children && <div className="mt-4 space-y-4 border-t border-zinc-100 pt-4">{children}</div>}
  </div>
);

export function BookingFieldsTab({ f, set }) {
  const fields = f.booking_fields || [];
  const upd = (i, patch) => set({ booking_fields: fields.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const move = (i, d) => {
    const a = [...fields];
    [a[i], a[i + d]] = [a[i + d], a[i]];
    set({ booking_fields: a });
  };
  const add = () => set({ booking_fields: [...fields, { id: `q${Date.now().toString(36)}`, label: "", type: "text", required: false, options: [] }] });
  return (
    <div className="space-y-4" data-testid="booking-questions-tab">
      <div className="rounded-lg border border-dashed border-zinc-200 p-4 text-sm text-zinc-500">
        Your name, email address, additional notes and guests are always asked. Add your own questions below.
      </div>
      {fields.map((q, i) => (
        <div key={q.id} className="space-y-3 rounded-lg border border-zinc-200 p-4" data-testid={`booking-field-${i}`}>
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="flex-1">
              <Label className="text-xs">Question</Label>
              <Input className="mt-1" value={q.label} placeholder="e.g. Company name" onChange={(e) => upd(i, { label: e.target.value })} data-testid={`booking-field-label-${i}`} />
            </div>
            <div className="sm:w-40">
              <Label className="text-xs">Input type</Label>
              <select className={`${sel} mt-1`} value={q.type} onChange={(e) => upd(i, { type: e.target.value })} data-testid={`booking-field-type-${i}`}>
                {Object.entries(FIELD_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
          </div>
          {q.type === "select" && (
            <div>
              <Label className="text-xs">Options (one per line)</Label>
              <Textarea className="mt-1" rows={3} value={(q.options || []).join("\n")} data-testid={`booking-field-options-${i}`}
                onChange={(e) => upd(i, { options: e.target.value.split("\n").map((o) => o.trimStart()).filter((o, k, arr) => o || k === arr.length - 1) })} />
            </div>
          )}
          <div className="flex items-center justify-between">
            <label className="flex items-center gap-2 text-sm text-zinc-700">
              <Switch checked={q.required} onCheckedChange={(c) => upd(i, { required: c })} data-testid={`booking-field-required-${i}`} /> Required
            </label>
            <div className="flex gap-1">
              <button type="button" disabled={i === 0} onClick={() => move(i, -1)} className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 disabled:opacity-30"><ChevronUp className="h-4 w-4" /></button>
              <button type="button" disabled={i === fields.length - 1} onClick={() => move(i, 1)} className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 disabled:opacity-30"><ChevronDown className="h-4 w-4" /></button>
              <button type="button" onClick={() => set({ booking_fields: fields.filter((_, j) => j !== i) })} className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 hover:text-red-600" data-testid={`booking-field-remove-${i}`}><Trash2 className="h-4 w-4" /></button>
            </div>
          </div>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={add} data-testid="add-booking-field-button"><Plus className="mr-1.5 h-4 w-4" />Add a question</Button>
    </div>
  );
}

export function RecurringTab({ f, set }) {
  const r = f.recurring || { enabled: false, freq: "weekly", max_count: 4 };
  const upd = (patch) => set({ recurring: { ...r, ...patch } });
  return (
    <ToggleCard title="Recurring event" desc="People can subscribe for recurring events. They choose how many times it repeats, up to your maximum."
      checked={r.enabled} onChange={(c) => upd({ enabled: c })} testId="et-recurring-toggle">
      <div className="flex flex-wrap items-center gap-2 text-sm text-zinc-700">
        Repeats
        <select className={`${sel} w-36`} value={r.freq} onChange={(e) => upd({ freq: e.target.value })} data-testid="et-recurring-freq">
          <option value="weekly">every week</option><option value="biweekly">every 2 weeks</option><option value="monthly">every month</option>
        </select>
        for a maximum of
        <Input type="number" min={2} max={24} className="w-20" value={r.max_count} onChange={(e) => upd({ max_count: Math.max(2, Math.min(24, Number(e.target.value) || 2)) })} data-testid="et-recurring-max" />
        occurrences
      </div>
    </ToggleCard>
  );
}

const STEPS = { before_24h: ["24 hours before event", "Email reminder to attendees a day before the meeting."], before_1h: ["1 hour before event", "Email reminder to attendees an hour before the meeting."], after_end: ["After event ends", "Follow-up email to attendees after the meeting ends."] };
const VARS = ["{ATTENDEE_NAME}", "{ORGANIZER_NAME}", "{EVENT_NAME}", "{EVENT_DATE}", "{EVENT_TIME}", "{TIMEZONE}", "{LOCATION}"];

export function WorkflowsTab({ f, set }) {
  const steps = f.workflows || [];
  const upd = (i, patch) => set({ workflows: steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  return (
    <div className="space-y-4" data-testid="workflows-tab">
      <p className="text-sm text-zinc-500">Emails are sent automatically to attendees of confirmed bookings. Messages are plain text; links are removed. Placeholders: {VARS.join(" ")}</p>
      {steps.map((s, i) => (
        <ToggleCard key={s.trigger} title={STEPS[s.trigger][0]} desc={STEPS[s.trigger][1]} checked={s.enabled} onChange={(c) => upd(i, { enabled: c })} testId={`workflow-toggle-${s.trigger}`}>
          <div><Label className="text-xs">Email subject</Label><Input className="mt-1" value={s.subject} onChange={(e) => upd(i, { subject: e.target.value })} data-testid={`workflow-subject-${s.trigger}`} /></div>
          <div><Label className="text-xs">Email body</Label><Textarea className="mt-1" rows={5} value={s.body} onChange={(e) => upd(i, { body: e.target.value })} data-testid={`workflow-body-${s.trigger}`} /></div>
        </ToggleCard>
      ))}
    </div>
  );
}

export function TeamHostsTab({ f, set }) {
  const api = useApi();
  const { data: team } = useQuery({ queryKey: ["team", f.team_id], queryFn: () => api("get", `/teams/${f.team_id}`) });
  const members = (team?.members || []).filter((m) => m.accepted && m.user_id);
  const hosts = f.host_ids?.length ? f.host_ids : members.map((m) => m.user_id);
  const toggle = (uid, on) => {
    const next = on ? [...new Set([...hosts, uid])] : hosts.filter((h) => h !== uid);
    if (!next.length) return toast.error("An event needs at least one host");
    set({ host_ids: next });
  };
  return (
    <div className="space-y-6" data-testid="team-hosts-tab">
      <div>
        <Label>Assignment</Label>
        <div className="mt-2 grid gap-3 sm:grid-cols-2">
          {[["round_robin", "Round Robin", "Cycle meetings between multiple team members."], ["collective", "Collective", "Schedule meetings when all selected team members are available."]].map(([k, t, d]) => (
            <button key={k} type="button" onClick={() => set({ scheduling_type: k })} data-testid={`scheduling-type-${k}`}
              className={`rounded-lg border p-4 text-left transition-colors ${f.scheduling_type === k ? "border-zinc-900 ring-1 ring-zinc-900" : "border-zinc-200 hover:border-zinc-300"}`}>
              <p className="text-sm font-semibold">{t}</p><p className="mt-1 text-xs text-zinc-500">{d}</p>
            </button>
          ))}
        </div>
      </div>
      <div>
        <Label>Hosts</Label>
        <p className="mt-1 text-xs text-zinc-500">Each host's default availability schedule is used.</p>
        <ul className="mt-3 divide-y divide-zinc-100 rounded-lg border border-zinc-200">
          {members.map((m) => (
            <li key={m.user_id} className="flex items-center justify-between px-4 py-3">
              <span className="text-sm">{m.name || m.email}</span>
              <Switch checked={hosts.includes(m.user_id)} onCheckedChange={(c) => toggle(m.user_id, c)} data-testid={`team-host-toggle-${m.email}`} />
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
