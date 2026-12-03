import dayjs from "dayjs";
import utc from "dayjs/plugin/utc";
import timezone from "dayjs/plugin/timezone";

dayjs.extend(utc);
dayjs.extend(timezone);

export { dayjs };

export const browserTz = () => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
};

const list = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
export const TIMEZONES = Array.from(new Set(["UTC", ...list]));

export const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
export const DAY_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function hmLabel(hm, fmt = 12) {
  const [h, m] = hm.split(":").map(Number);
  if (fmt === 24) return hm;
  const hh = h % 12 || 12;
  return `${hh}:${String(m).padStart(2, "0")}${h < 12 || h === 24 ? "am" : "pm"}`;
}

export const TIME_OPTIONS = (() => {
  const o = [];
  for (let m = 0; m < 24 * 60; m += 15) o.push(`${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`);
  o.push("23:59");
  return o;
})();

export const fmtTime = (iso, tz, fmt = 12) => dayjs(iso).tz(tz).format(fmt === 24 ? "HH:mm" : "h:mma");

export function scheduleSummary(av, fmt = 12) {
  const order = [1, 2, 3, 4, 5, 6, 0];
  const keyOf = (d) => (av[d] || []).map((r) => `${hmLabel(r.start, fmt)} - ${hmLabel(r.end, fmt)}`).join(", ");
  const groups = [];
  order.forEach((d) => {
    const k = keyOf(d);
    if (!k) return;
    const last = groups[groups.length - 1];
    if (last && last.key === k && order.indexOf(last.end) === order.indexOf(d) - 1) last.end = d;
    else groups.push({ key: k, start: d, end: d });
  });
  if (!groups.length) return ["No availability"];
  return groups.map((g) => `${DAY_SHORT[g.start]}${g.end !== g.start ? ` - ${DAY_SHORT[g.end]}` : ""}, ${g.key}`);
}

export const minutesLabel = (m) => (m % 60 === 0 && m >= 60 ? `${m / 60}h` : m > 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`);
