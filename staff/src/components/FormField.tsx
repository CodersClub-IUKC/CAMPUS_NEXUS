import { Autocomplete, Checkbox, FormControlLabel, MenuItem, TextField } from '@mui/material';
import dayjs from 'dayjs';
import { useEffect, useState } from 'react';
import { useChoicesQuery } from '../api';
import type { Choice, Field } from '../types';
import { Cell } from './Cell';

export type Value = string | boolean | string[] | File | null;

interface Props {
  field: Field; value: Value; error?: string; section: string; id: string; onChange: (value: Value) => void;
  /** Choices shared by every row of an inline. */
  choices?: Choice[];
  /** The answer that narrows these choices, when they depend on one. */
  within?: string; waitingFor?: string;
}

function RemoteChoice({ field, value, error, section, id, onChange, within, waitingFor }: Props) {
  const [text, setText] = useState('');
  const [term, setTerm] = useState('');
  const [open, setOpen] = useState(false);
  const [known, setKnown] = useState<Choice | null>(field.choices?.find((choice) => choice.value === value) ?? null);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(text === known?.label ? '' : text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text, known]);
  const { data, isFetching } = useChoicesQuery({ name: section, id, field: field.source!, q: term, within }, { skip: !open });
  const current = known?.value === value ? known : null;
  return (
    <Autocomplete
      options={data?.choices ?? []} value={current} loading={isFetching} filterOptions={(options) => options}
      onOpen={() => setOpen(true)} onClose={() => setOpen(false)} disabled={field.disabled || Boolean(waitingFor)}
      inputValue={text} onInputChange={(_event, next) => setText(next)} noOptionsText="No matches"
      getOptionKey={(choice) => choice.value} isOptionEqualToValue={(a, b) => a.value === b.value}
      onChange={(_event, choice) => { setKnown(choice); onChange(choice?.value ?? ''); }}
      renderInput={(params) => <TextField {...params} label={field.label} required={field.required} error={Boolean(error)} helperText={error ?? (waitingFor ? `Choose the ${waitingFor.toLowerCase()} first` : field.help || 'Type to search')} />}
    />
  );
}

/** Naming the types makes iPhones hand over a JPEG instead of their own format, which browsers can't show. */
const PICTURES = 'image/jpeg,image/png,image/webp,image/gif';

/** The picture just chosen, before it is sent. */
function Preview({ file }: { file: File }) {
  const [src, setSrc] = useState('');
  useEffect(() => {
    const url = URL.createObjectURL(file);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return src ? <img src={src} alt={`Chosen picture: ${file.name}`} /> : null;
}

export function FormField(props: Props) {
  const { field, value, error, onChange } = props;
  const choices = props.choices ?? field.choices ?? [];
  const shared = {
    label: field.label, required: field.required, disabled: field.disabled, error: Boolean(error),
    helperText: error ?? (field.help || undefined), fullWidth: true,
  };
  const text = typeof value === 'string' ? value : '';
  switch (field.kind) {
    case 'readonly':
      return <div className="fact"><span>{field.label}</span><div><Cell cell={field.cell!} long /></div></div>;
    case 'password_hash':
      return <div className="fact"><span>{field.label}</span><div>Stored securely. Nobody can read it.</div></div>;
    case 'bool':
      return (
        <div className="check">
          <FormControlLabel control={<Checkbox checked={value === true} disabled={field.disabled} onChange={(event) => onChange(event.target.checked)} />} label={field.label} />
          {(error || field.help) && <small className={error ? 'form-error' : undefined}>{error ?? field.help}</small>}
        </div>
      );
    case 'choice':
      if (field.remote) return <RemoteChoice {...props} />;
      if (choices.length > 12) {
        return (
          <Autocomplete
            options={choices} value={choices.find((choice) => choice.value === value) ?? null} disabled={field.disabled} getOptionKey={(choice) => choice.value}
            isOptionEqualToValue={(a, b) => a.value === b.value} onChange={(_event, choice) => onChange(choice?.value ?? '')}
            renderInput={(params) => <TextField {...params} {...shared} />}
          />
        );
      }
      return (
        <TextField select {...shared} value={choices.some((choice) => choice.value === value) ? text : ''} onChange={(event) => onChange(event.target.value)}>
          {!field.required && <MenuItem value=""><em>None</em></MenuItem>}
          {choices.map((choice) => <MenuItem key={choice.value} value={choice.value}>{choice.label}</MenuItem>)}
        </TextField>
      );
    case 'many': {
      const picked = Array.isArray(value) ? value : [];
      return (
        <Autocomplete
          multiple options={choices} value={choices.filter((choice) => picked.includes(choice.value))} disableCloseOnSelect disabled={field.disabled}
          getOptionKey={(choice) => choice.value} isOptionEqualToValue={(a, b) => a.value === b.value}
          onChange={(_event, next) => onChange(next.map((choice) => choice.value))}
          renderInput={(params) => <TextField {...params} {...shared} required={false} />}
        />
      );
    }
    case 'image': case 'file': {
      const chosen = value instanceof File ? value : null;
      return (
        <div className="file">
          <span className="file-label">{field.label}{field.required && ' *'}</span>
          {field.kind === 'image' && (chosen ? <Preview file={chosen} /> : text && <img src={text} alt="" />)}
          {field.kind === 'file' && text && <a className="more" href={text}>Open current file</a>}
          <label className="button quiet">{chosen ? chosen.name : text ? 'Replace' : 'Choose a file'}
            <input type="file" onClick={(event) => { event.currentTarget.value = ''; }} accept={field.kind === 'image' ? PICTURES : undefined} onChange={(event) => { const file = event.target.files?.[0]; if (file) onChange(file); }} />
          </label>
          {chosen && <button type="button" className="more" onClick={() => onChange(typeof field.value === 'string' ? field.value : '')}>Undo</button>}
          {!chosen && text && field.clearable && <button type="button" className="more" onClick={() => onChange(null)}>Remove</button>}
          {value === null && field.value && <span className="none">Removed when you save</span>}
          {(error || field.help) && <small className={error ? 'form-error' : undefined}>{error ?? field.help}</small>}
        </div>
      );
    }
    case 'date': case 'datetime':
      return (
        <TextField
          {...shared} type={field.kind === 'date' ? 'date' : 'datetime-local'} slotProps={{ inputLabel: { shrink: true } }}
          value={field.kind === 'date' ? text : toLocal(text)}
          onChange={(event) => onChange(field.kind === 'date' ? event.target.value : fromLocal(event.target.value))}
        />
      );
    case 'textarea':
      return <TextField {...shared} multiline minRows={3} value={text} onChange={(event) => onChange(event.target.value)} />;
    default:
      return (
        <TextField
          {...shared} value={text} onChange={(event) => onChange(event.target.value)} autoComplete={field.kind === 'password' ? 'new-password' : 'off'}
          type={field.kind === 'password' ? 'password' : field.kind === 'email' ? 'email' : 'text'}
          slotProps={{ htmlInput: { inputMode: field.kind === 'number' ? 'decimal' : undefined, maxLength: field.max ?? undefined } }}
        />
      );
  }
}

/* Moments are kept as UTC and typed in the reader's own time. */
export const toLocal = (iso: string) => (iso && dayjs(iso).isValid() ? dayjs(iso).format('YYYY-MM-DDTHH:mm') : '');
export const fromLocal = (local: string) => (local ? dayjs(local).toISOString() : '');
