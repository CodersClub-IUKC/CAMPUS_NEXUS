import { Checkbox, FormControlLabel } from '@mui/material';
import { useState } from 'react';
import { useDispatch } from 'react-redux';
import { notify, problem, useCheckImportMutation, useConfirmImportMutation, useModulesQuery } from '../api';
import { Icon } from '../components/Icon';
import { Download } from '../components/Loading';
import { Shell } from '../components/Shell';
import { Empty } from '../components/ui';
import { number, plural } from '../format';
import type { ImportCheck, ImportModule, Session } from '../types';

const RESULT = { CREATE: ['good', 'Will be added'], UPDATE: ['good', 'Will be updated'], DUPLICATE: ['wait', 'Skipped'], INVALID: ['bad', 'Has a problem'] } as const;
const heading = (name: string) => { const text = name.replace(/_/g, ' '); return text[0].toUpperCase() + text.slice(1); };

function Check({ check, onDone }: { check: ImportCheck; onDone: () => void }) {
  const dispatch = useDispatch();
  const [confirm, { isLoading }] = useConfirmImportMutation();
  const { counts } = check;
  const what = check.label.toLowerCase();
  const save = async () => {
    const result = await confirm(check.module);
    if (!result.data) { dispatch(notify([{ kind: 'error', text: problem(result.error) }])); return; }
    const { created, updated, skipped } = result.data;
    dispatch(notify([{ kind: 'success', text: `Import finished. ${number(created)} added, ${number(updated)} updated, ${number(skipped)} skipped.` }]));
    onDone();
  };
  return (
    <>
      <div className="page-head">
        <div>
          <p><button type="button" className="more" onClick={onDone}><Icon name="arrow-left" size={16} />Import and export</button></p>
          <h1>Check your {what}</h1>
          <p>Nothing is saved yet.</p>
        </div>
      </div>
      <dl className="stats">
        <div><dt>will be added</dt><dd>{number(counts.creates)}</dd></div>
        {counts.updates > 0 && <div><dt>will be updated</dt><dd>{number(counts.updates)}</dd></div>}
        <div><dt>already there, skipped</dt><dd>{number(counts.duplicates)}</dd></div>
        <div><dt>with a problem, skipped</dt><dd>{number(counts.invalid)}</dd></div>
      </dl>
      <div className="buttons">
        <button type="button" className="button solid" disabled={!counts.valid || isLoading} onClick={save}>{isLoading ? 'Importing' : counts.valid ? `Import ${plural(counts.valid, 'row')}` : 'Nothing to import'}</button>
        <button type="button" className="button quiet" onClick={onDone}>Cancel</button>
      </div>
      <div className="scroll check-table">
        <table>
          <thead><tr><th className="num">Row</th><th>Result</th>{check.columns.map((name) => <th key={name}>{heading(name)}</th>)}</tr></thead>
          <tbody>
            {check.rows.map((row) => (
              <tr key={row.row}>
                <td className="num">{row.row}</td>
                <td className="reason"><span className={`status ${RESULT[row.status][0]}`}>{RESULT[row.status][1]}</span>{row.error && <small>{row.error}</small>}</td>
                {row.values.map((value, i) => <td key={check.columns[i]}>{value}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {check.hidden > 0 && <p className="note">{plural(check.hidden, 'more row isn’t', 'more rows aren’t')} shown.</p>}
    </>
  );
}

function Module({ item, onChecked }: { item: ImportModule; onChecked: (check: ImportCheck) => void }) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [update, setUpdate] = useState(false);
  const [send, { isLoading, error, reset }] = useCheckImportMutation();
  const submit = async () => {
    const body = new FormData();
    body.append('file', file!);
    body.append('mode', update ? 'upsert' : 'create');
    const result = await send({ key: item.key, body });
    if (result.data) onChecked(result.data);
  };
  return (
    <li>
      <div className="module">
        <strong>{item.label}</strong>
        <span><Download className="more" href={item.export.xlsx}>Excel</Download><Download className="more" href={item.export.csv}>CSV</Download></span>
        {item.importable && <button type="button" className="button quiet" aria-expanded={open} onClick={() => setOpen(!open)}><Icon name="upload" />Import</button>}
      </div>
      {open && (
        <div className="import-box">
          <p>Fill in the template, then choose your file. You check everything before it is saved. <Download className="more" href={item.template.xlsx}>Get the template</Download></p>
          <div className="file">
            <label className="button quiet">{file ? file.name : 'Choose a CSV or Excel file'}<input type="file" onClick={(event) => { event.currentTarget.value = ''; }} accept=".csv,.xlsx" onChange={(event) => { setFile(event.target.files?.[0] ?? null); reset(); }} /></label>
            {item.updateable && <FormControlLabel control={<Checkbox checked={update} onChange={(event) => setUpdate(event.target.checked)} />} label="Also update records that already exist" />}
          </div>
          {error && <p className="form-error" role="alert">{problem(error)}</p>}
          <button type="button" className="button solid" disabled={!file || isLoading} onClick={submit}>{isLoading ? 'Checking' : 'Check the file'}</button>
        </div>
      )}
    </li>
  );
}

export function ImportExport({ session }: { session: Session }) {
  const { data, error } = useModulesQuery();
  const [check, setCheck] = useState<ImportCheck | null>(null);
  return (
    <Shell session={session}>
      {check ? <Check check={check} onDone={() => setCheck(null)} /> : (
        <>
          <div className="page-head"><div><h1>Import and export</h1><p>Download a list, or add many records at once from a spreadsheet.</p></div></div>
          {error && <Empty>{problem(error)}</Empty>}
          {data?.groups.length === 0 && <Empty>Your role has no lists to import or export.</Empty>}
          {data?.groups.map((group) => (
            <section key={group.label} className="group modules" aria-label={group.label}>
              <div className="section-head"><h2>{heading(group.label.toLowerCase())}</h2></div>
              <ul>{group.modules.map((item) => <Module key={item.key} item={item} onChecked={setCheck} />)}</ul>
            </section>
          ))}
        </>
      )}
    </Shell>
  );
}
