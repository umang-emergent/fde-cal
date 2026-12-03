import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Users, Trash2, Clock, ExternalLink, Mail } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { useApi, errMsg } from "@/lib/api";
import { minutesLabel } from "@/lib/time";

const slugify = (s) => s.toLowerCase().trim().replace(/[^a-z0-9-]/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "");

function FormDialog({ open, onClose, title, fields, onSubmit, cta, testId }) {
  const [v, setV] = useState(Object.fromEntries(fields.map((f) => [f.key, f.initial ?? ""])));
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="bg-white" data-testid={testId}>
        <DialogHeader><DialogTitle className="font-cal text-xl">{title}</DialogTitle></DialogHeader>
        <form className="space-y-4" onSubmit={async (e) => { e.preventDefault(); await onSubmit(v); }}>
          {fields.map((f) => (
            <div key={f.key}>
              <Label>{f.label}</Label>
              {f.options ? (
                <select className="mt-1.5 h-9 w-full rounded-md border border-zinc-300 bg-white px-3 text-sm" value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} data-testid={`${testId}-${f.key}`}>
                  {f.options.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              ) : (
                <Input className="mt-1.5" required={f.required} type={f.type || "text"} value={v[f.key]} data-testid={`${testId}-${f.key}`}
                  onChange={(e) => setV({ ...v, [f.key]: e.target.value, ...(f.key === "name" ? { slug: slugify(e.target.value) } : {}), ...(f.key === "title" ? { slug: slugify(e.target.value) } : {}) })} />
              )}
            </div>
          ))}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>Close</Button>
            <Button type="submit" data-testid={`${testId}-submit`}>{cta}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function Teams() {
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["teams"], queryFn: () => api("get", "/teams") });
  const [open, setOpen] = useState(false);
  const act = async (fn, msg) => { try { await fn(); toast.success(msg); qc.invalidateQueries({ queryKey: ["teams"] }); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <Shell title="Teams" subtitle="Create and manage teams to use collaborative features."
      actions={<Button onClick={() => setOpen(true)} data-testid="new-team-button"><Plus className="mr-1.5 h-4 w-4" />New team</Button>}>
      {isLoading ? <Spinner /> : (
        <div className="space-y-6">
          {data.invites.length > 0 && (
            <div className="space-y-2" data-testid="team-invites">
              <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">Pending invitations</p>
              {data.invites.map((t) => (
                <div key={t.id} className="flex items-center justify-between rounded-xl border border-amber-200 bg-amber-50/50 px-5 py-4" data-testid={`team-invite-${t.slug}`}>
                  <div className="flex items-center gap-3"><Mail className="h-4 w-4 text-amber-600" /><span className="text-sm">You've been invited to join <b>{t.name}</b></span></div>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" onClick={() => act(() => api("post", `/teams/${t.id}/decline`), "Invitation declined")} data-testid={`team-invite-decline-${t.slug}`}>Decline</Button>
                    <Button size="sm" onClick={() => act(() => api("post", `/teams/${t.id}/accept`), "You joined the team")} data-testid={`team-invite-accept-${t.slug}`}>Accept</Button>
                  </div>
                </div>
              ))}
            </div>
          )}
          {data.teams.length === 0 ? (
            <div className="flex flex-col items-center rounded-xl border border-dashed border-zinc-300 px-6 py-16 text-center" data-testid="teams-empty">
              <div className="mb-4 rounded-full bg-zinc-100 p-4"><Users className="h-6 w-6 text-zinc-600" /></div>
              <h2 className="font-cal text-lg">Cal.diy is better with teams</h2>
              <p className="mt-1 max-w-sm text-sm text-zinc-500">Add your team members to your event types. Use round-robin or collective scheduling.</p>
            </div>
          ) : (
            <ul className="divide-y divide-zinc-200 overflow-hidden rounded-xl border border-zinc-200 bg-white" data-testid="teams-list">
              {data.teams.map((t) => (
                <li key={t.id}>
                  <Link to={`/teams/${t.id}`} className="flex items-center justify-between px-5 py-4 hover:bg-zinc-50" data-testid={`team-row-${t.slug}`}>
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-zinc-900 font-cal text-white">{t.name[0]}</div>
                      <div><p className="text-sm font-semibold">{t.name}</p><p className="text-xs text-zinc-500">/team/{t.slug} · {t.member_count} member{t.member_count === 1 ? "" : "s"}</p></div>
                    </div>
                    <span className="rounded bg-zinc-100 px-2 py-0.5 text-xs capitalize text-zinc-600">{t.my_role}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {open && (
        <FormDialog open onClose={() => setOpen(false)} title="Create a new team" cta="Continue" testId="new-team-dialog"
          fields={[{ key: "name", label: "Team name", required: true }, { key: "slug", label: "Team URL" }]}
          onSubmit={async (v) => { try { const t = await api("post", "/teams", v); qc.invalidateQueries({ queryKey: ["teams"] }); toast.success("Team created"); nav(`/teams/${t.id}`); } catch (e) { toast.error(errMsg(e)); } }} />
      )}
    </Shell>
  );
}

export function TeamDetail() {
  const { id } = useParams();
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: t, isLoading, error } = useQuery({ queryKey: ["team", id], queryFn: () => api("get", `/teams/${id}`) });
  const [invite, setInvite] = useState(false);
  const [newEt, setNewEt] = useState(false);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["team", id] }); qc.invalidateQueries({ queryKey: ["teams"] }); };
  const act = async (fn, msg) => { try { const r = await fn(); toast.success(msg); refresh(); return r || true; } catch (e) { toast.error(errMsg(e)); return null; } };
  if (error) return <Shell title="Team" backTo="/teams"><p className="text-sm text-zinc-500">Team not found.</p></Shell>;
  if (isLoading) return <Shell title="Team" backTo="/teams"><Spinner /></Shell>;
  const admin = t.my_role === "owner" || t.my_role === "admin";
  return (
    <Shell title={t.name} subtitle={`/team/${t.slug}`} backTo="/teams"
      actions={<>
        <Button variant="outline" asChild><a href={`/team/${t.slug}`} target="_blank" rel="noreferrer" data-testid="team-preview-link"><ExternalLink className="mr-1.5 h-4 w-4" />Preview</a></Button>
        {t.my_role === "owner" && <Button variant="outline" size="icon" data-testid="team-delete-button"
          onClick={async () => { if (window.confirm("Delete this team and its event types?") && await act(() => api("delete", `/teams/${id}`), "Team deleted")) nav("/teams"); }}><Trash2 className="h-4 w-4" /></Button>}
      </>}>
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-zinc-200 bg-white" data-testid="team-event-types">
          <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-4">
            <h2 className="font-cal text-lg">Team event types</h2>
            {admin && <Button size="sm" onClick={() => setNewEt(true)} data-testid="new-team-event-type-button"><Plus className="mr-1 h-4 w-4" />New</Button>}
          </div>
          {t.event_types.length === 0 ? <p className="px-5 py-8 text-center text-sm text-zinc-500">No team event types yet.</p> : (
            <ul className="divide-y divide-zinc-100">
              {t.event_types.map((et) => (
                <li key={et.id}>
                  <Link to={admin ? `/event-types/${et.id}` : `/team/${t.slug}/${et.slug}`} className="flex items-center justify-between px-5 py-4 hover:bg-zinc-50" data-testid={`team-event-type-${et.slug}`}>
                    <div>
                      <p className="text-sm font-semibold">{et.title}</p>
                      <div className="mt-1.5 flex gap-1.5">
                        <span className="inline-flex items-center gap-1 rounded bg-zinc-100 px-2 py-0.5 text-xs"><Clock className="h-3 w-3" />{minutesLabel(et.length)}</span>
                        <span className="rounded bg-zinc-100 px-2 py-0.5 text-xs">{et.scheduling_type === "collective" ? "Collective" : "Round Robin"}</span>
                      </div>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="rounded-xl border border-zinc-200 bg-white" data-testid="team-members">
          <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-4">
            <h2 className="font-cal text-lg">Members</h2>
            {admin && <Button size="sm" onClick={() => setInvite(true)} data-testid="invite-member-button"><Plus className="mr-1 h-4 w-4" />Invite</Button>}
          </div>
          <ul className="divide-y divide-zinc-100">
            {t.members.map((m) => (
              <li key={m.email} className="flex items-center justify-between px-5 py-3" data-testid={`team-member-${m.email}`}>
                <div>
                  <p className="text-sm font-medium">{m.name || m.email}</p>
                  <p className="text-xs text-zinc-500">{m.email}</p>
                </div>
                <div className="flex items-center gap-2">
                  {!m.accepted && <span className="rounded bg-amber-50 px-2 py-0.5 text-xs text-amber-700">Pending</span>}
                  <span className="rounded bg-zinc-100 px-2 py-0.5 text-xs capitalize">{m.role}</span>
                  {admin && m.role !== "owner" && (
                    <button type="button" className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 hover:text-red-600" data-testid={`remove-member-${m.email}`}
                      onClick={() => act(() => api("delete", `/teams/${id}/members/${encodeURIComponent(m.email)}`), "Member removed")}><Trash2 className="h-4 w-4" /></button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>
      {invite && (
        <FormDialog open onClose={() => setInvite(false)} title="Invite team member" cta="Send invite" testId="invite-dialog"
          fields={[{ key: "email", label: "Email", type: "email", required: true }, { key: "role", label: "Role", initial: "member", options: [["member", "Member"], ["admin", "Admin"]] }]}
          onSubmit={async (v) => { if (await act(() => api("post", `/teams/${id}/invite`, v), "Invitation sent")) setInvite(false); }} />
      )}
      {newEt && (
        <FormDialog open onClose={() => setNewEt(false)} title="Add a new team event type" cta="Continue" testId="new-team-et-dialog"
          fields={[{ key: "title", label: "Title", required: true }, { key: "slug", label: "URL" }, { key: "length", label: "Duration (minutes)", type: "number", initial: 30, required: true },
            { key: "scheduling_type", label: "Assignment", initial: "round_robin", options: [["round_robin", "Round Robin"], ["collective", "Collective"]] }]}
          onSubmit={async (v) => { const et = await act(() => api("post", `/teams/${id}/event-types`, { ...v, length: Number(v.length) }), "Event type created"); if (et?.id) nav(`/event-types/${et.id}`); }} />
      )}
    </Shell>
  );
}
