import { useEffect, useState } from "react";
import { NavLink, Navigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Trash2, Zap, Webhook } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import TimezoneSelect from "@/components/TimezoneSelect";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { useApi, useMe, errMsg } from "@/lib/api";

const SECTIONS = [
  { group: "My Account", items: [{ id: "profile", label: "Profile" }, { id: "general", label: "General" }, { id: "appearance", label: "Appearance" }] },
  { group: "Developer", items: [{ id: "webhooks", label: "Webhooks", path: "/settings/developer/webhooks" }] },
];
const TRIGGERS = ["BOOKING_CREATED", "BOOKING_REQUESTED", "BOOKING_RESCHEDULED", "BOOKING_CANCELLED", "BOOKING_REJECTED"];

const Card = ({ title, desc, children }) => (
  <div className="rounded-xl border border-zinc-200 bg-white">
    <div className="border-b border-zinc-100 px-6 py-5">
      <h2 className="font-cal text-lg text-zinc-900">{title}</h2>
      <p className="mt-0.5 text-sm text-zinc-500">{desc}</p>
    </div>
    <div className="space-y-5 p-6">{children}</div>
  </div>
);

function useSaveMe() {
  const api = useApi();
  const qc = useQueryClient();
  return async (body) => {
    try { qc.setQueryData(["me"], await api("patch", "/me", body)); toast.success("Settings updated successfully"); }
    catch (e) { toast.error(errMsg(e)); }
  };
}

function Profile({ me }) {
  const save = useSaveMe();
  const [f, setF] = useState({ username: me.username, name: me.name, bio: me.bio || "" });
  const initials = (me.name || me.email || "?").split(" ").map((s) => s[0]).slice(0, 2).join("").toUpperCase();
  return (
    <Card title="Profile" desc="Manage settings for your Cal.diy profile">
      <div className="flex items-center gap-4">
        {me.avatar_url ? <img src={me.avatar_url} alt="" className="h-16 w-16 rounded-full object-cover" />
          : <div className="flex h-16 w-16 items-center justify-center rounded-full bg-zinc-200 font-cal text-xl">{initials}</div>}
        <p className="text-xs text-zinc-500">Your avatar comes from your sign-in account. Change it from the account menu.</p>
      </div>
      <div>
        <Label>Username</Label>
        <div className="mt-1.5 flex rounded-md border border-zinc-300">
          <span className="flex max-w-[45%] items-center truncate whitespace-nowrap border-r border-zinc-200 bg-zinc-50 px-3 text-sm text-zinc-500">{window.location.host}/</span>
          <input className="h-9 w-full rounded-r-md px-3 text-sm outline-none" value={f.username} data-testid="settings-username-input"
            onChange={(e) => setF({ ...f, username: e.target.value.toLowerCase() })} />
        </div>
      </div>
      <div><Label>Full name</Label><Input className="mt-1.5" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="settings-name-input" /></div>
      <div><Label>Email</Label><Input className="mt-1.5" value={me.email} disabled data-testid="settings-email-input" /></div>
      <div><Label>About</Label><Textarea className="mt-1.5" rows={4} value={f.bio} onChange={(e) => setF({ ...f, bio: e.target.value })} data-testid="settings-bio-input" /></div>
      <Button onClick={() => save(f)} data-testid="settings-profile-save">Update</Button>
    </Card>
  );
}

function General({ me }) {
  const save = useSaveMe();
  const [f, setF] = useState({ timezone: me.timezone, time_format: me.time_format, week_start: me.week_start });
  const sel = "h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm";
  return (
    <Card title="General" desc="Manage settings for your language and timezone">
      <div><Label>Timezone</Label><div className="mt-1.5"><TimezoneSelect value={f.timezone} onChange={(timezone) => setF({ ...f, timezone })} testId="settings-timezone-select" /></div></div>
      <div>
        <Label>Time format</Label>
        <select className={`${sel} mt-1.5`} value={f.time_format} onChange={(e) => setF({ ...f, time_format: Number(e.target.value) })} data-testid="settings-time-format-select">
          <option value={12}>12 hour</option><option value={24}>24 hour</option>
        </select>
        <p className="mt-1.5 text-xs text-zinc-500">This is an internal setting and will not affect how times are displayed on public booking pages for you or anyone booking you.</p>
      </div>
      <div>
        <Label>Start of week</Label>
        <select className={`${sel} mt-1.5`} value={f.week_start} onChange={(e) => setF({ ...f, week_start: e.target.value })} data-testid="settings-week-start-select">
          {["Sunday", "Monday", "Saturday"].map((d) => <option key={d}>{d}</option>)}
        </select>
      </div>
      <Button onClick={() => save(f)} data-testid="settings-general-save">Update</Button>
    </Card>
  );
}

function Appearance({ me }) {
  const save = useSaveMe();
  const [f, setF] = useState({ theme: me.theme, brand_color: me.brand_color, dark_brand_color: me.dark_brand_color });
  return (
    <Card title="Appearance" desc="Manage settings for your booking appearance">
      <div>
        <Label>Booking page theme</Label>
        <div className="mt-2 grid grid-cols-3 gap-3">
          {["system", "light", "dark"].map((t) => (
            <button key={t} type="button" onClick={() => setF({ ...f, theme: t })} data-testid={`theme-option-${t}`}
              className={`rounded-lg border p-3 text-left text-sm capitalize transition-colors ${f.theme === t ? "border-zinc-900 ring-1 ring-zinc-900" : "border-zinc-200 hover:border-zinc-300"}`}>
              <div className={`mb-2 h-12 rounded ${t === "dark" ? "bg-zinc-900" : t === "light" ? "border border-zinc-200 bg-white" : "bg-gradient-to-r from-white to-zinc-900"}`} />
              {t === "system" ? "System default" : t}
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        {[["brand_color", "Brand Color (Light Theme)"], ["dark_brand_color", "Brand Color (Dark Theme)"]].map(([k, l]) => (
          <div key={k}>
            <Label>{l}</Label>
            <div className="mt-1.5 flex items-center gap-2">
              <input type="color" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className="h-9 w-12 cursor-pointer rounded border border-zinc-300" data-testid={`settings-${k}-picker`} />
              <Input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`settings-${k}-input`} />
            </div>
          </div>
        ))}
      </div>
      <Button onClick={() => save(f)} data-testid="settings-appearance-save">Update</Button>
    </Card>
  );
}

function WebhookDialog({ open, onClose, onSave }) {
  const [f, setF] = useState({ subscriber_url: "", event_triggers: TRIGGERS, secret: "", active: true });
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="bg-white" data-testid="webhook-dialog">
        <DialogHeader>
          <DialogTitle>Create Webhook</DialogTitle>
          <DialogDescription>Receive meeting data in real-time when something happens in Cal.diy.</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div><Label>Subscriber URL</Label><Input className="mt-1.5" placeholder="https://example.com/webhook" value={f.subscriber_url} onChange={(e) => setF({ ...f, subscriber_url: e.target.value })} data-testid="webhook-url-input" /></div>
          <div>
            <Label>Event triggers</Label>
            <div className="mt-2 space-y-2">
              {TRIGGERS.map((t) => (
                <label key={t} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={f.event_triggers.includes(t)} data-testid={`webhook-trigger-${t}`}
                    onCheckedChange={(c) => setF({ ...f, event_triggers: c ? [...f.event_triggers, t] : f.event_triggers.filter((x) => x !== t) })} />
                  {t.replace("BOOKING_", "Booking ").toLowerCase().replace(/^\w/, (s) => s.toUpperCase())}
                </label>
              ))}
            </div>
          </div>
          <div><Label>Secret (optional)</Label><Input className="mt-1.5" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} data-testid="webhook-secret-input" /></div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={() => onSave(f)} data-testid="webhook-save-button">Create Webhook</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Webhooks() {
  const api = useApi();
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["webhooks"], queryFn: () => api("get", "/webhooks") });
  const [open, setOpen] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["webhooks"] });
  const run = async (fn, msg) => { try { const r = await fn(); if (msg) toast.success(msg); refresh(); return r; } catch (e) { toast.error(errMsg(e)); } };
  const ping = async (w) => {
    const r = await run(() => api("post", `/webhooks/${w.id}/ping`));
    if (r) (r.ok ? toast.success : toast.error)(`Ping ${r.ok ? "succeeded" : "failed"}${r.status ? ` (HTTP ${r.status})` : ""}`);
  };
  return (
    <Card title="Webhooks" desc="Receive meeting data in real-time when something happens in Cal.diy">
      {isLoading ? <Spinner /> : data.length === 0 ? (
        <div className="flex flex-col items-center py-8 text-center" data-testid="webhooks-empty">
          <div className="mb-3 rounded-full bg-zinc-100 p-3"><Webhook className="h-5 w-5" /></div>
          <p className="text-sm font-medium">No webhooks yet</p>
          <p className="text-sm text-zinc-500">Create a webhook to send booking events to another service.</p>
        </div>
      ) : (
        <ul className="divide-y divide-zinc-100 rounded-lg border border-zinc-200" data-testid="webhooks-list">
          {data.map((w) => (
            <li key={w.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between" data-testid={`webhook-row-${w.id}`}>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{w.subscriber_url}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">{w.event_triggers.map((t) => <span key={t} className="rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] font-medium text-zinc-600">{t}</span>)}</div>
              </div>
              <div className="flex items-center gap-2">
                <Switch checked={w.active} onCheckedChange={(c) => run(() => api("patch", `/webhooks/${w.id}`, { active: c }), "Webhook updated")} data-testid={`webhook-active-${w.id}`} />
                <Button size="sm" variant="outline" onClick={() => ping(w)} data-testid={`webhook-ping-${w.id}`}><Zap className="mr-1 h-3.5 w-3.5" />Ping test</Button>
                <Button size="icon" variant="outline" className="h-8 w-8" onClick={() => run(() => api("delete", `/webhooks/${w.id}`), "Webhook deleted")} data-testid={`webhook-delete-${w.id}`}><Trash2 className="h-4 w-4" /></Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Button onClick={() => setOpen(true)} data-testid="new-webhook-button"><Plus className="mr-1.5 h-4 w-4" />New</Button>
      {open && <WebhookDialog open onClose={() => setOpen(false)} onSave={async (f) => { if (await run(() => api("post", "/webhooks", f), "Webhook created successfully")) setOpen(false); }} />}
    </Card>
  );
}

export default function Settings() {
  const { section } = useParams();
  const { data: me } = useMe();
  const valid = ["profile", "general", "appearance", "webhooks"];
  const [key, setKey] = useState(0);
  useEffect(() => setKey((k) => k + 1), [me]);
  if (!valid.includes(section)) return <Navigate to="/settings/my-account/profile" replace />;
  return (
    <Shell title="Settings" subtitle="Manage your account, booking appearance and developer settings.">
      <div className="flex flex-col gap-8 lg:flex-row">
        <nav className="shrink-0 space-y-5 lg:w-52" data-testid="settings-nav">
          {SECTIONS.map((g) => (
            <div key={g.group}>
              <p className="mb-1.5 px-3 text-xs font-medium uppercase tracking-wider text-zinc-400">{g.group}</p>
              {g.items.map((it) => (
                <NavLink key={it.id} to={it.path || `/settings/my-account/${it.id}`} data-testid={`settings-nav-${it.id}`}
                  className={({ isActive }) => `block rounded-md px-3 py-1.5 text-sm transition-colors ${isActive ? "bg-zinc-100 font-medium text-zinc-900" : "text-zinc-600 hover:bg-zinc-50"}`}>
                  {it.label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="min-w-0 max-w-3xl flex-1" key={`${section}-${key}`}>
          {section === "profile" && <Profile me={me} />}
          {section === "general" && <General me={me} />}
          {section === "appearance" && <Appearance me={me} />}
          {section === "webhooks" && <Webhooks />}
        </div>
      </div>
    </Shell>
  );
}
