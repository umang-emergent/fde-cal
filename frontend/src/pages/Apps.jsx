import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useApi, errMsg } from "@/lib/api";
import { Search } from "lucide-react";
import Shell from "@/components/Shell";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

const APPS = [
  { slug: "webhooks", name: "Webhooks", category: "Automation", desc: "Automate booking workflows by sending real-time event payloads to any URL.", color: "#111827", builtIn: true, to: "/settings/developer/webhooks" },
  { slug: "google-calendar", name: "Google Calendar", category: "Calendar", desc: "Check Google Calendar for conflicts and add bookings to it.", color: "#4285F4" },
  { slug: "office365-calendar", name: "Outlook Calendar", category: "Calendar", desc: "Microsoft Office 365 calendar sync for conflict checking.", color: "#0078D4" },
  { slug: "apple-calendar", name: "Apple Calendar", category: "Calendar", desc: "Sync your iCloud calendar via CalDAV.", color: "#111111" },
  { slug: "caldav", name: "CalDav Server", category: "Calendar", desc: "Connect any CalDAV-compatible calendar server.", color: "#6B7280" },
  { slug: "daily-video", name: "Cal Video", category: "Conferencing", desc: "Built-in video conferencing powered by Daily.", color: "#111827" },
  { slug: "zoom", name: "Zoom Video", category: "Conferencing", desc: "Automatically create Zoom meetings for your bookings.", color: "#2D8CFF" },
  { slug: "google-meet", name: "Google Meet", category: "Conferencing", desc: "Generate Google Meet links for your events.", color: "#00897B" },
  { slug: "msteams", name: "Microsoft Teams", category: "Conferencing", desc: "Create Microsoft Teams meetings automatically.", color: "#5059C9" },
  { slug: "hubspot", name: "HubSpot", category: "CRM", desc: "Create HubSpot meetings for bookings with your contacts.", color: "#FF7A59" },
  { slug: "zohocrm", name: "Zoho CRM", category: "CRM", desc: "Log bookings as events in Zoho CRM.", color: "#E42527" },
  { slug: "pipedrive", name: "Pipedrive", category: "CRM", desc: "Sync bookings with Pipedrive deals and contacts.", color: "#017737" },
  { slug: "stripe", name: "Stripe", category: "Payment", desc: "Collect payments for paid bookings.", color: "#635BFF" },
  { slug: "ga4", name: "Google Analytics", category: "Analytics", desc: "Track visits to your booking pages.", color: "#F9AB00" },
  { slug: "basecamp", name: "Basecamp", category: "Other", desc: "Add bookings to your Basecamp project schedule.", color: "#1D2D35" },
];
const CATS = ["All", "Calendar", "Conferencing", "CRM", "Automation", "Payment", "Analytics", "Other"];

function GoogleCalendarAction() {
  const api = useApi();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const { data } = useQuery({ queryKey: ["gcal-status"], queryFn: () => api("get", "/integrations/google/status") });
  useEffect(() => {
    const r = params.get("gcal");
    if (!r) return;
    r === "connected" ? toast.success("Google Calendar connected") : toast.error("Could not connect Google Calendar. Please try again.");
    setParams({}, { replace: true });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;
  if (!data.configured) return (
    <div className="space-y-1.5">
      <Button size="sm" variant="outline" disabled data-testid="app-install-google-calendar">Requires setup</Button>
      <p className="text-[11px] text-zinc-400" data-testid="gcal-setup-hint">Add Google OAuth keys. Redirect URI: <span className="break-all font-mono">{data.redirect_uri}</span></p>
    </div>
  );
  const connect = async () => {
    try { window.location.href = (await api("get", "/integrations/google/connect")).authorization_url; } catch (e) { toast.error(errMsg(e)); }
  };
  if (data.connected) return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="rounded bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700" data-testid="gcal-connected-badge">Connected{data.email ? ` · ${data.email}` : ""}</span>
      <Button size="sm" variant="outline" data-testid="gcal-disconnect-button"
        onClick={async () => { await api("delete", "/integrations/google/disconnect"); qc.invalidateQueries({ queryKey: ["gcal-status"] }); toast.success("Google Calendar disconnected"); }}>Disconnect</Button>
    </div>
  );
  return (
    <div className="space-y-1.5">
      <Button size="sm" onClick={connect} data-testid="gcal-connect-button">{data.needs_reconnect ? "Reconnect" : "Connect"}</Button>
      <p className="text-[11px] text-zinc-400" data-testid="gcal-redirect-hint">Authorized redirect URI in Google Cloud: <span className="break-all font-mono">{data.redirect_uri}</span></p>
    </div>
  );
}

function GoogleMeetAction() {
  const api = useApi();
  const { data } = useQuery({ queryKey: ["gcal-status"], queryFn: () => api("get", "/integrations/google/status") });
  if (!data) return null;
  if (data.connected) return (
    <div className="space-y-1.5">
      <span className="inline-block rounded bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700" data-testid="gmeet-active-badge">Active · via Google Calendar</span>
      <p className="text-[11px] text-zinc-400">Add "Google Meet" as a location on any event type.</p>
    </div>
  );
  return (
    <div className="space-y-1.5">
      <Button size="sm" variant="outline" disabled data-testid="app-install-google-meet">{data.configured ? "Connect Google Calendar first" : "Requires setup"}</Button>
    </div>
  );
}

export default function Apps() {
  const [cat, setCat] = useState("All");
  const [q, setQ] = useState("");
  const list = APPS.filter((a) => (cat === "All" || a.category === cat) && a.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <Shell title="App Store" subtitle="Connecting people, technology and the workplace.">
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-1 overflow-x-auto">
          {CATS.map((c) => (
            <button key={c} type="button" onClick={() => setCat(c)} data-testid={`apps-category-${c.toLowerCase()}`}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm transition-colors ${cat === c ? "bg-zinc-900 text-white" : "text-zinc-600 hover:bg-zinc-100"}`}>{c}</button>
          ))}
        </div>
        <div className="relative sm:w-64">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
          <Input className="pl-9" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} data-testid="apps-search-input" />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" data-testid="apps-grid">
        {list.map((a) => (
          <div key={a.slug} className="flex flex-col rounded-xl border border-zinc-200 bg-white p-5 transition-colors hover:border-zinc-300" data-testid={`app-card-${a.slug}`}>
            <div className="flex items-start justify-between">
              <div className="flex h-11 w-11 items-center justify-center rounded-lg font-cal text-lg text-white" style={{ background: a.color }}>{a.name[0]}</div>
              <span className="rounded bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-600">{a.category}</span>
            </div>
            <h3 className="mt-4 text-sm font-semibold text-zinc-900">{a.name}</h3>
            <p className="mt-1 flex-1 text-sm text-zinc-500">{a.desc}</p>
            <div className="mt-4">
              {a.slug === "google-calendar" ? <GoogleCalendarAction /> : a.slug === "google-meet" ? <GoogleMeetAction /> : a.builtIn ? (
                <Button asChild size="sm" variant="outline" data-testid={`app-open-${a.slug}`}><Link to={a.to}>Installed · Configure</Link></Button>
              ) : (
                <Button size="sm" variant="outline" disabled data-testid={`app-install-${a.slug}`} title="This app needs API credentials configured by the instance admin.">Requires setup</Button>
              )}
            </div>
          </div>
        ))}
      </div>
      <p className="mt-6 text-xs text-zinc-400">Third-party apps need OAuth credentials configured on the server before they can be installed on this instance.</p>
    </Shell>
  );
}
