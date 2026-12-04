// How stored numbers are written on the page. Nothing here changes a value beyond rounding it for display.

/** Minutes as hours and minutes: 200.4 is "3 h 20 min". */
export function hm(minutes: number): string {
  const total = Math.round(minutes);
  const hours = Math.floor(total / 60);
  return hours > 0 ? `${hours} h ${total % 60} min` : `${total} min`;
}

export const percent = (fraction: number): string => `${(fraction * 100).toFixed(1)}%`;

/** The time of day of a frame stamp such as "2027-03-01 00:05". */
export const timeOf = (stamp: string): string => stamp.slice(11);

/** The date of a frame stamp, written out: "1 March 2027". */
export function dateOf(stamp: string): string {
  const date = new Date(`${stamp.slice(0, 10)}T00:00:00Z`);
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

/** A length of time in whole days when it is one, in hours otherwise: 86400 is "1 day", 43200 is "12 hours". */
export function span(seconds: number): string {
  const days = seconds / 86400;
  const [value, unit] = Number.isInteger(days) ? [days, "day"] : [Math.round(seconds / 360) / 10, "hour"];
  return `${value} ${unit}${value === 1 ? "" : "s"}`;
}
