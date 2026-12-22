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

export function formatTs(ms: number | null | undefined, timeZone: string): string {
  if (ms === null || ms === undefined) return "未知";
  return msToZonedInput(ms, timeZone).replace("T", " ");
}
