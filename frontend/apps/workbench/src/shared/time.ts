/** Timezone-aware date helpers shared by filters, dialogs, and comparison views. */

function getTimeZoneOffsetMs(utcMs: number, timeZone: string): number {
  const p = zonedParts(utcMs, timeZone);
  const asUtc = Date.UTC(
    Number(p.year),
    Number(p.month) - 1,
    Number(p.day),
    Number(p.hour) % 24,
    Number(p.minute),
    Number(p.second),
  );
  return asUtc - Math.floor(utcMs / 1000) * 1000;
}

function zonedParts(utcMs: number, timeZone: string): Record<string, string> {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
  const parts: Record<string, string> = {};
  for (const part of fmt.formatToParts(new Date(utcMs))) parts[part.type] = part.value;
  return parts;
}

function wallClockToMs(wallUtc: number, timeZone: string): number {
  try {
    const cand = wallUtc - getTimeZoneOffsetMs(wallUtc, timeZone);
    return wallUtc - getTimeZoneOffsetMs(cand, timeZone);
  } catch {
    return wallUtc;
  }
}

export function zonedDateStartMs(isoDate: string, timeZone: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return null;
  const [, y, m, d] = match;
  return wallClockToMs(Date.UTC(Number(y), Number(m) - 1, Number(d)), timeZone);
}

export function zonedDateEndMs(isoDate: string, timeZone: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return null;
  const [, y, m, d] = match;
  const next = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d) + 1));
  const nextStart = zonedDateStartMs(next.toISOString().slice(0, 10), timeZone);
  return nextStart === null ? null : nextStart - 1;
}

/** Parse a `datetime-local` value as wall-clock time in the given zone. */
export function zonedDateTimeToMs(value: string, timeZone: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/.exec(value);
  if (!match) return null;
  const [, y, m, d, hh, mm, ss] = match;
  return wallClockToMs(
    Date.UTC(Number(y), Number(m) - 1, Number(d), Number(hh), Number(mm), Number(ss ?? 0)),
    timeZone,
  );
}

/** Format epoch milliseconds for a `datetime-local` input in the given zone. */
export function msToZonedInput(ms: number, timeZone: string): string {
  const p = zonedParts(ms, timeZone);
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:${p.second}`;
}

/** "2026-01-31" as the calendar shows it in the given zone. */
export const zonedDay = (ms: number, timeZone: string) => msToZonedInput(ms, timeZone).slice(0, 10);

export function formatTs(ms: number | null | undefined, timeZone: string): string {
  if (ms === null || ms === undefined) return "未知";
  return msToZonedInput(ms, timeZone).replace("T", " ");
}

/** Date and time without seconds, for reading rather than for auditing. */
export function formatMinute(ms: number | null | undefined, timeZone: string): string {
  return ms === null || ms === undefined ? "未知" : formatTs(ms, timeZone).slice(0, 16);
}

/** "3 天 4 小时" for long spans, "11 小时 24 分钟" within two days, "12 分钟" below an hour. */
export function formatHours(hours: number): string {
  const minutes = Math.round(hours * 60);
  if (minutes < 60) return `${minutes} 分钟`;
  if (hours < 48) {
    const rest = minutes % 60;
    return `${Math.floor(minutes / 60)} 小时${rest ? ` ${rest} 分钟` : ""}`;
  }
  const whole = Math.round(hours);
  const rest = whole % 24;
  return `${Math.floor(whole / 24)} 天${rest ? ` ${rest} 小时` : ""}`;
}

/** First and last day of "2026-12", "2026-W52" (weeks start on Monday), or "2026-12-23". */
function periodDays(period: string): [string, string] | null {
  const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  const month = /^(\d{4})-(\d{2})$/.exec(period);
  if (month) return [`${period}-01`, iso(Date.UTC(Number(month[1]), Number(month[2]), 0))];
  const week = /^(\d{4})-W(\d{2})$/.exec(period);
  if (week) {
    // 4 January always lies in week 1.
    const jan4 = Date.UTC(Number(week[1]), 0, 4);
    const weekday = (new Date(jan4).getUTCDay() + 6) % 7;
    const monday = jan4 + ((Number(week[2]) - 1) * 7 - weekday) * 86_400_000;
    return [iso(monday), iso(monday + 6 * 86_400_000)];
  }
  return /^\d{4}-\d{2}-\d{2}$/.test(period) ? [period, period] : null;
}

/** The time a statistics period covers, in the zone it was counted in. */
export function periodRange(
  period: string,
  timeZone: string,
): { start_ts_ms: number; end_ts_ms: number } | null {
  const days = periodDays(period);
  const start = days && zonedDateStartMs(days[0], timeZone);
  const end = days && zonedDateEndMs(days[1], timeZone);
  return start === null || end === null ? null : { start_ts_ms: start, end_ts_ms: end };
}
