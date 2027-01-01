import type { Field, Inline, InlineRow, RecordPage } from './types';
import type { Value } from './components/FormField';
import { plainAmount } from './format';

export type Values = Record<string, Value>;
/** A row of an inline as it stands on the page. New rows have no id. */
export interface Row extends InlineRow { key: string; removed: boolean }
export type Rows = Record<string, Row[]>;

const editable = (field: Field) => !['readonly', 'password_hash'].includes(field.kind);

/** Whole amounts are shown without the ".00" the database keeps. */
const starting = (field: Field): Value =>
  (field.kind === 'number' && typeof field.value === 'string' ? field.value.replace(/\.0+$/, '') : field.value ?? '');

export function startingValues(page: RecordPage): Values {
  const values: Values = {};
  const take = (field: Field) => { if (editable(field)) values[field.name] = starting(field); };
  page.groups.forEach((group) => group.fields.forEach(take));
  page.inlines.forEach((inline) => inline.rows.forEach((row) => row.fields.forEach(take)));
  return values;
}

export const startingRows = (page: RecordPage): Rows =>
  Object.fromEntries(page.inlines.map((inline) => [inline.prefix, inline.rows.map((row) => ({ ...row, key: String(row.id), removed: false }))]));

/** A blank row. Its fields are renamed when the form is sent, so rows can come and go. */
export function blankRow(inline: Inline, key: string): { row: Row; values: Values } {
  const rename = (name: string) => name.replace('__prefix__', key);
  const fields = inline.template!.fields.map((field) => ({ ...field, name: rename(field.name) }));
  const hidden = inline.template!.hidden.map((field) => ({ ...field, name: rename(field.name) }));
  return {
    row: { id: null, name: '', key, removed: false, fields, hidden },
    values: Object.fromEntries(fields.filter(editable).map((field) => [field.name, starting(field)])),
  };
}

/** Fields that only matter for some answers. Hidden ones aren't sent, so Django keeps its own defaults. */
export function isShown(section: string, name: string, values: Values): boolean {
  if (section === 'fee' && ['duration_months', 'grace_days', 'max_missed_cycles', 'allow_installments'].includes(name)) {
    return values.fee_type === 'subscription';
  }
  if (section === 'payment' && ['purpose', 'title', 'amount_due', 'due_date'].includes(name)) return !values.fee;
  if (section === 'announcement') {
    if (name === 'association' || name === 'faculty') return !('audience' in values) || values.audience === name;
    if (name === 'cabinet') return values.audience === 'guild' || Boolean(values.cabinet);
  }
  return true;
}

function append(body: FormData, field: Field, name: string, value: Value) {
  switch (field.kind) {
    case 'bool': if (value === true) body.append(name, 'on'); break;
    case 'many': (Array.isArray(value) ? value : []).forEach((item) => body.append(name, item)); break;
    case 'datetime': {
      const moment = typeof value === 'string' && value ? new Date(value).toISOString() : '';
      body.append(`${name}_0`, moment.slice(0, 10));
      body.append(`${name}_1`, moment.slice(11, 19));
      break;
    }
    case 'image': case 'file':
      if (value instanceof File) body.append(name, value);
      else if (value === null && field.value) body.append(`${name}-clear`, 'on');
      break;
    case 'number': body.append(name, plainAmount(String(value ?? ''))); break;
    default: body.append(name, String(value ?? ''));
  }
}

/** What Django's own admin form would have sent. Also returns each sent name's name on the page. */
export function formBody(page: RecordPage, values: Values, rows: Rows) {
  const body = new FormData();
  const sentAs: Record<string, string> = {};
  for (const field of page.groups.flatMap((group) => group.fields)) {
    if (editable(field) && isShown(page.section.name, field.name, values)) append(body, field, field.name, values[field.name]);
  }
  for (const inline of page.inlines) {
    // Sending no rows tells Django to leave this list alone.
    const kept = inline.elsewhere ? [] : rows[inline.prefix].filter((row) => row.id !== null || !row.removed);
    body.append(`${inline.prefix}-TOTAL_FORMS`, String(kept.length));
    body.append(`${inline.prefix}-INITIAL_FORMS`, String(inline.elsewhere ? 0 : inline.initial));
    kept.forEach((row, index) => {
      const rename = (name: string) => name.replace(`${inline.prefix}-${row.id === null ? row.key : index}-`, `${inline.prefix}-${index}-`);
      row.hidden.forEach((field) => body.append(rename(field.name), field.value));
      row.fields.filter(editable).forEach((field) => {
        sentAs[rename(field.name)] = field.name;
        append(body, field, rename(field.name), values[field.name]);
      });
      if (row.removed) body.append(`${inline.prefix}-${index}-DELETE`, 'on');
    });
  }
  return { body, sentAs };
}
