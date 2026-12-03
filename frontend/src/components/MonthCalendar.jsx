import { ChevronLeft, ChevronRight } from "lucide-react";
import { dayjs } from "@/lib/time";

const LABELS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];

export default function MonthCalendar({ month, onMonthChange, available, selected, onSelect, weekStart = "Sunday", tz, loading }) {
  const offset = weekStart === "Monday" ? 1 : weekStart === "Saturday" ? 6 : 0;
  const first = month.startOf("month");
  const lead = (first.day() - offset + 7) % 7;
  const days = Array.from({ length: first.daysInMonth() }, (_, i) => first.add(i, "day"));
  const today = dayjs().tz(tz).format("YYYY-MM-DD");
  const isCurrent = month.format("YYYY-MM") === dayjs().tz(tz).format("YYYY-MM");
  return (
    <div data-testid="month-calendar">
      <div className="mb-5 flex items-center justify-between">
        <h3 className="text-base font-semibold text-zinc-900" data-testid="calendar-month-label">
          {month.format("MMMM")} <span className="font-normal text-zinc-500">{month.format("YYYY")}</span>
        </h3>
        <div className="flex gap-1">
          <button type="button" disabled={isCurrent} onClick={() => onMonthChange(month.subtract(1, "month"))} data-testid="calendar-prev-month"
            className="rounded-md p-1.5 text-zinc-600 hover:bg-zinc-100 disabled:opacity-30 disabled:hover:bg-transparent">
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button type="button" onClick={() => onMonthChange(month.add(1, "month"))} data-testid="calendar-next-month"
            className="rounded-md p-1.5 text-zinc-600 hover:bg-zinc-100">
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center">
        {LABELS.map((_, i) => (
          <div key={i} className="pb-2 text-[11px] font-medium tracking-wide text-zinc-500">{LABELS[(i + offset) % 7]}</div>
        ))}
        {Array.from({ length: lead }).map((_, i) => <div key={`e${i}`} />)}
        {days.map((d) => {
          const key = d.format("YYYY-MM-DD");
          const ok = available.has(key);
          const sel = key === selected;
          return (
            <button key={key} type="button" disabled={!ok} onClick={() => onSelect(key)} data-testid={`calendar-day-${key}`}
              className={`relative aspect-square w-full rounded-md text-sm transition-colors duration-150 ${
                sel ? "bg-brand font-semibold text-brand-fg"
                  : ok ? "bg-zinc-100 font-semibold text-zinc-900 hover:ring-2 hover:ring-zinc-900"
                    : "text-zinc-400"} ${loading ? "animate-pulse" : ""}`}>
              {d.date()}
              {key === today && <span className={`absolute bottom-1.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full ${sel ? "bg-white" : "bg-zinc-900"}`} />}
            </button>
          );
        })}
      </div>
    </div>
  );
}
