import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Globe, MoreHorizontal, Star, Trash2, Clock } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useApi, useMe, errMsg } from "@/lib/api";
import { scheduleSummary } from "@/lib/time";

export default function Availability() {
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const { data, isLoading } = useQuery({ queryKey: ["schedules"], queryFn: () => api("get", "/schedules") });
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const refresh = () => { qc.invalidateQueries({ queryKey: ["schedules"] }); qc.invalidateQueries({ queryKey: ["me"] }); };

  const create = async (e) => {
    e.preventDefault();
    try {
      const s = await api("post", "/schedules", { name, timezone: me.timezone });
      toast.success(`Schedule created successfully`);
      refresh();
      nav(`/availability/${s.id}`);
    } catch (err) { toast.error(errMsg(err)); }
  };
  const setDefault = async (s) => {
    try { await api("post", `/schedules/${s.id}/default`); toast.success("Schedule updated successfully"); refresh(); } catch (e) { toast.error(errMsg(e)); }
  };
  const remove = async (s) => {
    try { await api("delete", `/schedules/${s.id}`); toast.success("Schedule deleted successfully"); refresh(); } catch (e) { toast.error(errMsg(e)); }
  };

  return (
    <Shell title="Availability" subtitle="Configure times when you are available for bookings."
      actions={<Button onClick={() => { setName(""); setOpen(true); }} data-testid="new-schedule-button"><Plus className="mr-1.5 h-4 w-4" />New</Button>}>
      {isLoading ? <Spinner /> : data.length === 0 ? (
        <div className="flex flex-col items-center rounded-xl border border-dashed border-zinc-300 px-6 py-16 text-center" data-testid="schedules-empty">
          <div className="mb-4 rounded-full bg-zinc-100 p-4"><Clock className="h-6 w-6 text-zinc-600" /></div>
          <h2 className="font-cal text-lg">Create an availability schedule</h2>
          <p className="mt-1 max-w-sm text-sm text-zinc-500">Creating availability schedules allows you to manage availability across event types.</p>
        </div>
      ) : (
        <ul className="divide-y divide-zinc-200 overflow-hidden rounded-xl border border-zinc-200 bg-white" data-testid="schedules-list">
          {data.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-zinc-50" data-testid={`schedule-row-${s.id}`}>
              <Link to={`/availability/${s.id}`} className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-zinc-900" data-testid="schedule-name">{s.name}</span>
                  {s.is_default && <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700" data-testid="schedule-default-badge">Default</span>}
                </div>
                <div className="mt-1 space-y-0.5">
                  {scheduleSummary(s.availability, me.time_format).map((l) => <p key={l} className="text-sm text-zinc-500">{l}</p>)}
                </div>
                <p className="mt-1.5 flex items-center gap-1 text-xs text-zinc-500"><Globe className="h-3.5 w-3.5" />{s.timezone}</p>
              </Link>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="icon" className="h-8 w-8" data-testid={`schedule-menu-${s.id}`}><MoreHorizontal className="h-4 w-4" /></Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="bg-white">
                  {!s.is_default && <DropdownMenuItem onClick={() => setDefault(s)} data-testid={`schedule-set-default-${s.id}`}><Star className="mr-2 h-4 w-4" />Set as default</DropdownMenuItem>}
                  <DropdownMenuItem disabled={s.is_default} onClick={() => remove(s)} className="text-red-600 focus:text-red-600" data-testid={`schedule-delete-${s.id}`}><Trash2 className="mr-2 h-4 w-4" />Delete</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="bg-white" data-testid="new-schedule-dialog">
          <DialogHeader><DialogTitle className="font-cal text-xl">Add a new schedule</DialogTitle></DialogHeader>
          <form onSubmit={create} className="space-y-4">
            <div>
              <Label htmlFor="sname">Name</Label>
              <Input id="sname" className="mt-1.5" required placeholder="Working Hours" value={name} onChange={(e) => setName(e.target.value)} data-testid="new-schedule-name-input" />
            </div>
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Close</Button>
              <Button type="submit" data-testid="new-schedule-submit">Continue</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Shell>
  );
}
