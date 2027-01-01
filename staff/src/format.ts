import dayjs, { type Dayjs } from 'dayjs';

const whole = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 });
export const number = (value: number) => whole.format(value);

/** 8,400,000 becomes 8.4M, 846,000 becomes 846K. */
export function short(value: number): string {
  const size = Math.abs(value);
  if (size >= 999_500) return `${(value / 1e6).toFixed(1).replace(/\.0$/, '')}M`;
  if (size >= 10_000) return `${Math.round(value / 1e3)}K`;
  return number(value);
}

export const plural = (count: number, one: string, many = `${one}s`) => `${number(count)} ${count === 1 ? one : many}`;

export function greeting(now: Dayjs = dayjs()) {
  const hour = now.hour();
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
}

const daysFrom = (date: string, now: Dayjs) => dayjs(date).startOf('day').diff(now.startOf('day'), 'day');

export function countdown(date: string, now: Dayjs = dayjs()) {
  const days = daysFrom(date, now);
  return days <= 0 ? 'today' : days === 1 ? 'tomorrow' : `in ${days} days`;
}

export function due(date: string | null, now: Dayjs = dayjs()): { text: string; late: boolean } {
  if (!date) return { text: 'No due date', late: false };
  const days = daysFrom(date, now);
  if (days < 0) return { text: `${plural(-days, 'day')} late`, late: true };
  return { text: days === 0 ? 'Today' : days === 1 ? 'Tomorrow' : `In ${days} days`, late: false };
}

/** Today and yesterday by name, other days by date. */
export function day(date: string, now: Dayjs = dayjs()) {
  const days = daysFrom(date, now);
  if (days === 0) return 'Today';
  if (days === -1) return 'Yesterday';
  return dayjs(date).format(dayjs(date).year() === now.year() ? 'D MMMM' : 'D MMM YYYY');
}

export const time = (date: string) => dayjs(date).format('h:mm a');

/** What to type back into an amount box: digits, without separators. */
export const plainAmount = (text: string) => text.replace(/[,\s]/g, '');

/** "Membership Fee - 30000.00" reads better as "Membership Fee - 30,000". */
export const tidy = (text: string) => text.replace(/\b(\d{4,})\.00\b/g, (_all, amount) => number(Number(amount)));
