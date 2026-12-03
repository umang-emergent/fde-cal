import { useState } from "react";
import { Plus, Trash2, Copy } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Checkbox } from "@/components/ui/checkbox";
import { Button } from "@/components/ui/button";
import { DAYS, TIME_OPTIONS, hmLabel } from "@/lib/time";

export function TimeSelect({ value, onChange, fmt, testId }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
      className="h-9 rounded-md border border-zinc-300 bg-white px-2 text-sm text-zinc-800 hover:border-zinc-400 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
      {TIME_OPTIONS.map((t) => <option key={t} value={t}>{hmLabel(t, fmt)}</option>)}
    </select>
  );
}

export function RangesEditor({ ranges, onChange, fmt, prefix }) {
  const set = (i, k, v) => onChange(ranges.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const add = () => {
    const last = ranges[ranges.length - 1];
    const idx = last ? TIME_OPTIONS.indexOf(last.end) : 36;
    const s = TIME_OPTIONS[Math.min(idx + 4, TIME_OPTIONS.length - 2)] || "09:00";
    const e = TIME_OPTIONS[Math.min(idx + 8, TIME_OPTIONS.length - 1)] || "17:00";
    onChange([...ranges, last ? { start: s, end: e } : { start: "09:00", end: "17:00" }]);
  };
  return (
    <div className="space-y-2">
      {ranges.map((r, i) => (
        <div key={i} className="flex items-center gap-2">
          <TimeSelect value={r.start} onChange={(v) => set(i, "start", v)} fmt={fmt} testId={`${prefix}-start-${i}`} />
          <span className="text-zinc-400">-</span>
          <TimeSelect value={r.end} onChange={(v) => set(i, "end", v)} fmt={fmt} testId={`${prefix}-end-${i}`} />
          {i === 0 ? (
            <button type="button" onClick={add} className="rounded-md p-2 text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900" data-testid={`${prefix}-add-range`}>
              <Plus className="h-4 w-4" />
            </button>
          ) : (
            <button type="button" onClick={() => onChange(ranges.filter((_, j) => j !== i))} className="rounded-md p-2 text-zinc-500 hover:bg-zinc-100 hover:text-red-600" data-testid={`${prefix}-remove-range-${i}`}>
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

function CopyTimes({ day, onApply }) {
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState([]);
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); setSel([]); }}>
      <PopoverTrigger asChild>
        <button type="button" className="rounded-md p-2 text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900" data-testid={`copy-times-${day}`}>
          <Copy className="h-4 w-4" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-52 border-zinc-200 bg-white p-3 shadow-lg">
        <p className="mb-2 text-xs font-medium uppercase tracking-wider text-zinc-500">Copy times to</p>
        <label className="flex items-center gap-2 py-1 text-sm">
          <Checkbox checked={sel.length === 6} onCheckedChange={(c) => setSel(c ? [0, 1, 2, 3, 4, 5, 6].filter((d) => d !== day) : [])} />
          Select all
        </label>
        {DAYS.map((d, i) => i !== day && (
          <label key={d} className="flex items-center gap-2 py-1 text-sm">
            <Checkbox checked={sel.includes(i)} data-testid={`copy-to-${i}`}
              onCheckedChange={(c) => setSel(c ? [...sel, i] : sel.filter((x) => x !== i))} />
            {d}
          </label>
        ))}
        <Button size="sm" className="mt-2 w-full" data-testid="copy-times-apply" onClick={() => { onApply(sel); setOpen(false); }}>Apply</Button>
      </PopoverContent>
    </Popover>
  );
}

export default function WeeklyEditor({ value, onChange, fmt = 12 }) {
  const setDay = (d, ranges) => onChange(value.map((r, i) => (i === d ? ranges : r)));
  const copyTo = (from, days) => onChange(value.map((r, i) => (days.includes(i) ? value[from].map((x) => ({ ...x })) : r)));
  return (
    <div className="divide-y divide-zinc-100" data-testid="weekly-editor">
      {DAYS.map((name, d) => {
        const on = value[d].length > 0;
        return (
          <div key={name} className="flex flex-col gap-3 py-4 sm:flex-row sm:items-start" data-testid={`day-row-${d}`}>
            <label className="flex w-36 shrink-0 items-center gap-3 pt-1.5">
              <Switch checked={on} data-testid={`day-toggle-${d}`}
                onCheckedChange={(c) => setDay(d, c ? [{ start: "09:00", end: "17:00" }] : [])} />
              <span className={`text-sm font-medium ${on ? "text-zinc-900" : "text-zinc-400"}`}>{name}</span>
            </label>
            {on ? (
              <div className="flex items-start gap-1">
                <RangesEditor ranges={value[d]} onChange={(r) => setDay(d, r)} fmt={fmt} prefix={`day-${d}`} />
                <CopyTimes day={d} onApply={(days) => copyTo(d, days)} />
              </div>
            ) : (
              <span className="pt-2 text-sm text-zinc-400">Unavailable</span>
            )}
          </div>
        );
      })}
    </div>
  );
}
