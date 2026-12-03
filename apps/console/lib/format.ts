const TZ = process.env.TRILHO_TZ ?? "America/New_York";

export function money(cents: number): string {
  return (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

export function moneyShort(cents: number): string {
  const dollars = cents / 100;
  return dollars >= 1000 ? `$${(dollars / 1000).toFixed(1)}k` : `$${Math.round(dollars)}`;
}

export function time(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", { timeZone: TZ, hour: "numeric", minute: "2-digit" });
}

export function timeSeconds(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    timeZone: TZ, hour: "numeric", minute: "2-digit", second: "2-digit",
  });
}

export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", { timeZone: TZ, month: "short", day: "numeric" });
}

export function dayLong(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    timeZone: TZ, month: "short", day: "numeric", year: "numeric",
  });
}

export function dateTime(iso: string): string {
  return `${day(iso)}, ${time(iso)}`;
}

export function todayLong(): string {
  return new Date().toLocaleDateString("en-US", { timeZone: TZ, weekday: "long", month: "short", day: "numeric" });
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes < 60) return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function percent(rate: number, digits = 1): string {
  return `${(rate * 100).toFixed(digits)}%`;
}

const DECLINES: Record<string, string> = {
  insufficient_funds: "insufficient funds",
  do_not_honor: "do not honor",
  processor_timeout: "processor timeout",
};

export function declineReason(code: string | null): string {
  return code ? (DECLINES[code] ?? code.replaceAll("_", " ")) : "unknown reason";
}

export function shortId(id: string): string {
  return id.length > 14 ? `${id.slice(0, 11)}…` : id;
}
