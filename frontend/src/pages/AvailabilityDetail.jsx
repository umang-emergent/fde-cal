import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Trash2, Pencil } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import WeeklyEditor, { RangesEditor } from "@/components/WeeklyEditor";
import TimezoneSelect from "@/components/TimezoneSelect";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Calendar } from "@/components/ui/calendar";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { useApi, useMe, errMsg } from "@/lib/api";
import { dayjs, hmLabel } from "@/lib/time";

function OverrideDialog({ open, onClose, onAdd, fmt, taken }) {
  const [dates, setDates] = useState([]);
  const [unavailable, setUnavailable] = useState(false);
  const [ranges, setRanges] = useState([{ start: "09:00", end: "17:00" }]);
  const add = () => {
    onAdd(dates.map((d) => ({ date: dayjs(d).format("YYYY-MM-DD"), ranges: unavailable ? [] : ranges })));
    onClose();
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="bg-white sm:max-w-2xl" data-testid="date-override-dialog">
        <DialogHeader><DialogTitle>Select the dates to override</DialogTitle></DialogHeader>
        <div className="flex flex-col gap-6 sm:flex-row">
          <Calendar mode="multiple" selected={dates} onSelect={(d) => setDates(d || [])}
            disabled={[{ before: new Date() }, ...taken.map((t) => dayjs(t).toDate())]} className="rounded-md border border-zinc-200" />
          <div className="flex-1 space-y-4">
            {dates.length > 0 ? (
              <>
                <p className="text-sm font-medium">Which hours are you free?</p>
                {!unavailable && <RangesEditor ranges={ranges} onChange={setRanges} fmt={fmt} prefix="override" />}
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={unavailable} onCheckedChange={setUnavailable} data-testid="override-unavailable-toggle" />
                  Mark unavailable (All day)
                </label>
              </>
            ) : <p className="text-sm text-zinc-500">Pick one or more dates on the calendar.</p>}
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Close</Button>
          <Button disabled={!dates.length} onClick={add} data-testid="override-add-submit">Add Override</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function AvailabilityDetail() {
  const { id } = useParams();
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const { data, isLoading, error } = useQuery({ queryKey: ["schedule", id], queryFn: () => api("get", `/schedules/${id}`) });
  const [f, setF] = useState(null);
  const [editName, setEditName] = useState(false);
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (data) setF(data); }, [data]);

  if (error) return <Shell title="Availability" backTo="/availability"><p className="text-sm text-zinc-500">Schedule not found.</p></Shell>;
  if (isLoading || !f) return <Shell title="Availability" backTo="/availability"><Spinner /></Shell>;

  const save = async () => {
    setSaving(true);
    try {
      const s = await api("patch", `/schedules/${id}`, { name: f.name, timezone: f.timezone, availability: f.availability, date_overrides: f.date_overrides });
      if (f.is_default && !data.is_default) await api("post", `/schedules/${id}/default`);
      qc.setQueryData(["schedule", id], { ...s, is_default: f.is_default || s.is_default });
      qc.invalidateQueries({ queryKey: ["schedules"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      toast.success("Schedule updated successfully");
    } catch (e) { toast.error(errMsg(e)); } finally { setSaving(false); }
  };
  const remove = async () => {
    try { await api("delete", `/schedules/${id}`); qc.invalidateQueries({ queryKey: ["schedules"] }); toast.success("Schedule deleted successfully"); nav("/availability"); }
    catch (e) { toast.error(errMsg(e)); }
  };
  const fmt = me.time_format;
  const overrides = [...f.date_overrides].sort((a, b) => a.date.localeCompare(b.date));
  const addOverrides = (list) => {
    const map = Object.fromEntries(f.date_overrides.map((o) => [o.date, o]));
    list.forEach((o) => { map[o.date] = o; });
    setF({ ...f, date_overrides: Object.values(map) });
  };

  const titleNode = editName ? (
    <input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} onBlur={() => setEditName(false)}
      className="rounded border border-zinc-300 px-2 font-cal text-2xl outline-none" data-testid="schedule-name-input" />
  ) : (
    <button type="button" onClick={() => setEditName(true)} className="group flex items-center gap-2" data-testid="schedule-name-edit">
      {f.name} <Pencil className="h-4 w-4 text-zinc-400 group-hover:text-zinc-900" />
    </button>
  );

  return (
    <Shell title={titleNode} subtitle={`${f.timezone}`} backTo="/availability"
      actions={<>
        <label className="mr-2 flex items-center gap-2 text-sm text-zinc-600">
          Set to Default <Switch checked={!!f.is_default} disabled={data.is_default} onCheckedChange={(c) => setF({ ...f, is_default: c })} data-testid="schedule-default-toggle" />
        </label>
        <Button variant="outline" size="icon" disabled={data.is_default} onClick={remove} data-testid="schedule-delete-button"><Trash2 className="h-4 w-4" /></Button>
        <Button onClick={save} disabled={saving} data-testid="schedule-save-button">{saving ? "Saving..." : "Save"}</Button>
      </>}>
      <div className="flex flex-col gap-6 lg:flex-row">
        <div className="min-w-0 flex-1 space-y-6">
          <section className="rounded-xl border border-zinc-200 bg-white px-6 py-2">
            <WeeklyEditor value={f.availability} onChange={(availability) => setF({ ...f, availability })} fmt={fmt} />
          </section>
          <section className="rounded-xl border border-zinc-200 bg-white p-6" data-testid="date-overrides-section">
            <h3 className="text-sm font-semibold text-zinc-900">Date overrides</h3>
            <p className="mt-1 text-sm text-zinc-500">Add dates when your availability changes from your daily hours.</p>
            {overrides.length > 0 && (
              <ul className="mt-4 divide-y divide-zinc-100 rounded-lg border border-zinc-200">
                {overrides.map((o) => (
                  <li key={o.date} className="flex items-center justify-between px-4 py-3" data-testid={`override-row-${o.date}`}>
                    <div>
                      <p className="text-sm font-medium">{dayjs(o.date).format("dddd, MMMM D")}</p>
                      <p className="text-xs text-zinc-500">{o.ranges.length ? o.ranges.map((r) => `${hmLabel(r.start, fmt)} - ${hmLabel(r.end, fmt)}`).join(", ") : "Unavailable"}</p>
                    </div>
                    <button type="button" className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 hover:text-red-600" data-testid={`override-remove-${o.date}`}
                      onClick={() => setF({ ...f, date_overrides: f.date_overrides.filter((x) => x.date !== o.date) })}><Trash2 className="h-4 w-4" /></button>
                  </li>
                ))}
              </ul>
            )}
            <Button variant="outline" size="sm" className="mt-4" onClick={() => setOverrideOpen(true)} data-testid="add-override-button"><Plus className="mr-1.5 h-4 w-4" />Add an override</Button>
          </section>
        </div>
        <aside className="w-full space-y-2 lg:w-72">
          <p className="text-sm font-medium text-zinc-800">Timezone</p>
          <TimezoneSelect value={f.timezone} onChange={(timezone) => setF({ ...f, timezone })} testId="schedule-timezone-select" />
        </aside>
      </div>
      {overrideOpen && <OverrideDialog open onClose={() => setOverrideOpen(false)} onAdd={addOverrides} fmt={fmt} taken={f.date_overrides.map((o) => o.date)} />}
    </Shell>
  );
}
