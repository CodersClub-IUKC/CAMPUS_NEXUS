import dayjs from 'dayjs';
import { number, time } from '../format';
import type { CellValue } from '../types';

const GOOD = /^(active|paid|approved|published|resolved|recorded|registered|activated|eligible|waived)$/i;
const BAD = /^(suspended|rejected|cancelled|reversed|overdue|not eligible|ineligible|unpaid)$/i;
export const tone = (status: string) => (GOOD.test(status) ? 'good' : BAD.test(status) ? 'bad' : 'wait');

const date = (value: string) => dayjs(value).format('D MMM YYYY');

/** "Membership Fee - 30000.00" reads better as "Membership Fee - 30,000". */
const tidy = (text: string) => text.replace(/\b(\d{4,})\.00\b/g, (_all, amount) => number(Number(amount)));

/** `ours` is the association everything on the page belongs to, so its name isn't repeated in every row. */
export function Cell({ cell, long = false, ours }: { cell: CellValue; long?: boolean; ours?: string }) {
  const { type, value } = cell;
  switch (type) {
    case 'empty': return <span className="none">{long ? 'Not set' : '–'}</span>;
    case 'status': return <span className={`status ${tone(String(value))}`}>{value}</span>;
    case 'bool': return <span className={value ? undefined : 'none'}>{value ? 'Yes' : 'No'}</span>;
    case 'date': return <>{date(String(value))}</>;
    case 'datetime': return <span title={time(String(value))}>{date(String(value))}{long && `, ${time(String(value))}`}</span>;
    case 'money': case 'number': return <>{number(Number(value))}</>;
    case 'image': return <img className="thumb" src={String(value)} alt="" loading="lazy" />;
    case 'file': return <a className="more" href={String(value)}>Open file</a>;
    default: return <>{tidy(ours ? String(value).replace(` → ${ours}`, '').replace(`${ours} - `, '') : String(value))}</>;
  }
}
export const isNumeric = (cell?: CellValue) => cell?.type === 'money' || cell?.type === 'number';
