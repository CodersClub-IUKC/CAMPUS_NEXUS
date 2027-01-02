import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useDispatch } from 'react-redux';
import { useBlocker, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { notify, problem, saveErrors, useDeletionQuery, useRecordQuery, useRunActionMutation, useSaveRecordMutation } from '../api';
import { Cell } from '../components/Cell';
import { Confirm } from '../components/Confirm';
import { FormField, type Value } from '../components/FormField';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { Empty, More } from '../components/ui';
import { blankRow, formBody, isShown, startingRows, startingValues, type Rows, type Values } from '../forms';
import { number, tidy } from '../format';
import type { Action, Choice, Field, FieldErrors, Inline, RecordPage as Page, Session } from '../types';

const sentence = (title: string) => title[0] + title.slice(1).toLowerCase();
const WIDE = ['textarea', 'image', 'file', 'many'];

function DeleteQuestion({ page, onDone, onCancel }: { page: Page; onDone: () => void; onCancel: () => void }) {
  const dispatch = useDispatch();
  const id = String(page.id);
  const { data, error } = useDeletionQuery({ name: page.section.name, id });
  const [run, { isLoading }] = useRunActionMutation();
  if (!data && !error) return null;
  const body = error ? problem(error) : data!.blocked ? data!.why : data!.also.length
    ? <><p>This also deletes what is linked to it:</p><ul className="also">{data!.also.map((item) => <li key={item.label}>{number(item.count)} {item.label}</li>)}</ul><p>It can't be undone.</p></>
    : "It can't be undone.";
  return (
    <Confirm
      question={{ title: `Delete ${page.name}?`, body, confirm: 'Delete', danger: true, blocked: Boolean(error) || data!.blocked }} busy={isLoading} onCancel={onCancel}
      onConfirm={async () => {
        const form = new FormData();
        form.append('post', 'yes');
        const result = await run({ name: page.section.name, path: `${id}/delete/`, body: form });
        if (result.data) { dispatch(notify([{ kind: 'success', text: `${page.name} is deleted.` }])); onDone(); } else {
          dispatch(notify([{ kind: 'error', text: problem(result.error) }]));
          onCancel();
        }
      }}
    />
  );
}

function InlineList({ inline, page, rows, values, errors, setRows, setValue, addValues }: {
  inline: Inline; page: Page; rows: Rows[string]; values: Values; errors: FieldErrors;
  setRows: (rows: Rows[string]) => void; setValue: (name: string, value: Value) => void; addValues: (values: Values) => void;
}) {
  const nextKey = useRef(0);
  const shared = useMemo(() => {
    const found: Record<string, Choice[]> = {};
    for (const field of inline.template?.fields ?? []) if (field.source && field.choices && !field.remote) found[field.source] = field.choices;
    return found;
  }, [inline]);
  const add = () => {
    const made = blankRow(inline, `new${nextKey.current++}`);
    addValues(made.values);
    setRows([...rows, made.row]);
  };
  const live = rows.filter((row) => !row.removed).length;
  const fieldFor = (field: Field) => (
    <FormField
      key={field.name} field={field} value={values[field.name] ?? ''} error={errors[field.name]?.[0]} section={page.section.name} id={page.id ? String(page.id) : 'new'}
      choices={field.source ? shared[field.source] : undefined} onChange={(value) => setValue(field.name, value)}
    />
  );
  return (
    <section className="group inline" aria-label={inline.title}>
      <div className="section-head"><h2>{sentence(inline.title)}</h2></div>
      {errors[inline.prefix]?.map((message) => <p key={message} className="form-error" role="alert">{message}</p>)}
      {inline.elsewhere
        ? <p>There are {number(inline.initial)}. <More href={`/staff/${inline.section}/`}>Open the full list</More></p>
        : rows.length === 0 && <p className="none">None yet.</p>}
      {rows.map((row) => (row.removed
        ? <div key={row.key} className="inline-row removed"><span>{row.name || `New ${inline.one}`} will be removed when you save.</span><button type="button" className="more" onClick={() => setRows(rows.map((other) => (other === row ? { ...row, removed: false } : other)))}>Keep it</button></div>
        : (
          <div key={row.key} className="inline-row">
            <div className="fields">{row.fields.map(fieldFor)}</div>
            {(inline.can_delete || row.id === null) && (
              <button type="button" className="icon-button" aria-label={`Remove ${row.name || `new ${inline.one}`}`} onClick={() => setRows(row.id === null ? rows.filter((other) => other !== row) : rows.map((other) => (other === row ? { ...row, removed: true } : other)))}><Icon name="trash" /></button>
            )}
          </div>
        )))}
      {inline.can_add && inline.template && (inline.max === null || live < inline.max) && <button type="button" className="button quiet" onClick={add}><Icon name="plus" />Add {inline.one}</button>}
    </section>
  );
}

interface Added { section: string; id: number; name: string }

/** `refreshing` is true while the saved copy is on its way. The form waits, so nothing typed then is lost. */
function RecordForm({ page, id, refreshing, added, onAdded }: {
  page: Page; id: string; refreshing: boolean; added: Added | null; onAdded: (added: Added) => void;
}) {
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const name = page.section.name;
  const [values, setValues] = useState<Values>(() => startingValues(page));
  const [rows, setRows] = useState<Rows>(() => startingRows(page));
  const [dirty, setDirty] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [asking, setAsking] = useState<Action | 'delete' | null>(null);
  const [save, { isLoading: saving }] = useSaveRecordMutation();
  const [run, { isLoading: running }] = useRunActionMutation();
  const top = useRef<HTMLDivElement>(null);
  const leaving = useRef(false);
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && !leaving.current && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const setValue = (field: string, value: Value) => {
    const stale = page.groups.flatMap((group) => group.fields).filter((other) => other.depends_on === field);
    setValues((old) => ({ ...old, [field]: value, ...Object.fromEntries(stale.map((other) => [other.name, ''])) }));
    setDirty(true);
    setErrors((old) => (old[field] ? Object.fromEntries(Object.entries(old).filter(([key]) => key !== field)) : old));
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const { body, sentAs } = formBody(page, values, rows);
    const result = await save({ name, id, body });
    if (result.data) {
      const saved = result.data;
      setDirty(false);
      dispatch(notify([...(page.id ? [{ kind: 'success' as const, text: 'Saved.' }] : []), ...saved.messages]));
      if (!page.id) onAdded({ section: name, id: saved.id, name: tidy(saved.name) });
      return;
    }
    const found = Object.fromEntries(Object.entries(saveErrors(result.error)).map(([key, messages]) => [sentAs[key] ?? key, messages]));
    setErrors(found);
    requestAnimationFrame(() => {
      const first = document.querySelector<HTMLElement>('.record-page [aria-invalid="true"], .record-page .form-error');
      (first ?? top.current)?.scrollIntoView({ block: 'center' });
      first?.focus?.();
    });
  };
  const act = async (reason: string) => {
    const action = asking as Action;
    const body = new FormData();
    let path = 'action/';
    if (action.record_only) path = `${id}/tools/${action.name}/`;
    else { body.append('action', action.name); body.append('id', id); }
    if (reason) body.append('reason', reason);
    const result = await run({ name, path, body });
    dispatch(notify(result.data?.messages ?? [{ kind: 'error', text: problem(result.error) }]));
    setAsking(null);
  };

  /** What a choice list needs to know about the answer it depends on. */
  const narrowing = (field: Field) => {
    if (!field.depends_on) return {};
    const within = String(values[field.depends_on] ?? '');
    const parent = page.groups.flatMap((group) => group.fields).find((other) => other.name === field.depends_on)!;
    return { within, waitingFor: within ? undefined : parent.label };
  };
  const shownNames = new Set(page.groups.flatMap((group) => group.fields.map((field) => field.name)));
  // Anything complained about that isn't on the page still has to be said.
  const inlineNames = new Set(page.inlines.flatMap((inline) => [inline.prefix, ...rows[inline.prefix].flatMap((row) => row.fields.map((field) => field.name))]));
  const general = Object.entries(errors).filter(([key]) => !inlineNames.has(key) && !(shownNames.has(key) && isShown(name, key, values)))
    .flatMap(([key, messages]) => messages.map((message) => (key ? `${sentence(key.replace(/_/g, ' '))}: ${message}` : message)));
  return (
    <form className="record-page" onSubmit={submit} noValidate inert={refreshing}>
      <div className="page-head" ref={top}>
        <div className="record-title">
          {page.picture && (name === 'event'
            ? <a className="picture tall" href={page.picture} target="_blank" rel="noreferrer"><img src={page.picture} alt={`Poster for ${page.name}. Opens full size`} /></a>
            : <img className="picture" src={page.picture} alt="" />)}
          <div>
            <p><Go className="back" href={`/staff/${name}/`}><Icon name="arrow-left" size={16} />{page.section.title}</Go></p>
            <h1>{tidy(page.name)}</h1>
          </div>
        </div>
        {(page.tools.length > 0 || page.can_delete || page.password_url) && (
          <div className="buttons">
            {page.tools.map((tool, i) => (
              <button
                key={tool.name} type="button" className={tool.danger ? 'button quiet' : i === 0 ? 'button solid' : 'button quiet'} disabled={dirty} title={dirty ? 'Save or undo your changes first' : undefined}
                onClick={() => (tool.page ? navigate(`/${name}/${id}/${tool.page}`) : setAsking(tool))}
              >
                {tool.label}
              </button>
            ))}
            {page.password_url && <Go className="button quiet" href={page.password_url}>Set a new password</Go>}
            {page.can_delete && <button type="button" className="icon-button" aria-label={`Delete ${page.name}`} onClick={() => setAsking('delete')}><Icon name="trash" /></button>}
          </div>
        )}
      </div>
      {page.facts.length > 0 && <dl className="stats">{page.facts.map((fact) => <div key={fact.label}><dt>{fact.label}</dt><dd>{/^\d+$/.test(fact.value) ? number(Number(fact.value)) : fact.value}</dd></div>)}</dl>}
      {added && <p className="form-done" role="status">{added.name} is added. <More href={`/staff/${name}/${added.id}`}>Open it</More></p>}
      {general.length > 0 && <div className="form-problem" role="alert">{general.map((message) => <p key={message}>{message}</p>)}</div>}
      {page.groups.map((group, index) => {
        const fields = group.fields.filter((field) => isShown(name, field.name, values) && !(field.cell?.type === 'image' && page.picture) && !(field.kind === 'readonly' && field.label === 'Photo' && group.fields.some((other) => other.name === 'photo')));
        if (!fields.length) return null;
        return (
          <section key={group.title || index} className="group" aria-label={group.title || 'Details'}>
            {group.title && <div className="section-head"><h2>{sentence(group.title)}</h2></div>}
            {group.description && <p className="note">{group.description}</p>}
            <div className="fields">
              {fields.map((field) => (
                <div key={field.name} className={WIDE.includes(field.kind) ? 'wide-field' : undefined}>
                  {field.kind === 'readonly' && field.cell?.type === 'image'
                    ? <div className="fact"><span>{field.label}</span><Cell cell={field.cell} /></div>
                    : <FormField field={field} value={values[field.name] ?? (field.name in values ? null : '')} error={errors[field.name]?.[0]} section={name} id={id} {...narrowing(field)} onChange={(value) => setValue(field.name, value)} />}
                </div>
              ))}
            </div>
          </section>
        );
      })}
      {page.inlines.filter((inline) => inline.elsewhere || inline.rows.length || inline.can_add).map((inline) => (
        <InlineList
          key={inline.prefix} inline={inline} page={page} rows={rows[inline.prefix]} values={values} errors={errors} setValue={setValue}
          setRows={(next) => { setRows((old) => ({ ...old, [inline.prefix]: next })); setDirty(true); }}
          addValues={(added) => setValues((old) => ({ ...old, ...added }))}
        />
      ))}
      {page.can_save && (dirty || !page.id) && (
        <div className={page.id ? 'save-bar floating' : 'save-bar'}>
          <button type="submit" className="button solid" disabled={saving}>{saving ? 'Saving' : page.id ? 'Save changes' : 'Save'}</button>
          {page.id
            ? <button type="button" className="button quiet" onClick={() => { setValues(startingValues(page)); setRows(startingRows(page)); setErrors({}); setDirty(false); }}>Undo changes</button>
            : <Go className="button quiet" href={`/staff/${name}/`}>{added ? 'Done' : 'Cancel'}</Go>}
        </div>
      )}
      {asking === 'delete' && <DeleteQuestion page={page} onCancel={() => setAsking(null)} onDone={() => { leaving.current = true; navigate(`/${name}`, { replace: true }); }} />}
      {asking && asking !== 'delete' && (
        <Confirm question={{ title: `${asking.label}?`, body: asking.confirm, confirm: asking.label, danger: asking.danger, reason: asking.reason }} busy={running} onCancel={() => setAsking(null)} onConfirm={act} />
      )}
      {blocker.state === 'blocked' && (
        <Confirm question={{ title: 'Leave without saving?', body: "Your changes on this page haven't been saved.", confirm: 'Leave', danger: true }} onCancel={() => blocker.reset()} onConfirm={() => blocker.proceed()} />
      )}
    </form>
  );
}

export function RecordPage({ session }: { session: Session }) {
  const { section: name = '', id = '' } = useParams();
  const navigate = useNavigate();
  const [last, setLast] = useState<Added | null>(null);
  const [round, setRound] = useState(0);
  const added = id === 'new' && last?.section === name ? last : null;
  const [params] = useSearchParams();
  const { currentData, error, fulfilledTimeStamp, isFetching } = useRecordQuery({ name, id, search: id === 'new' && params.size ? `?${params}` : '' });
  // Some lists take a single record, so there is no second one to add.
  useEffect(() => {
    if (added && error && 'status' in error && error.status === 403) navigate(`/${name}/${added.id}`, { replace: true });
  }, [added, error, name, navigate]);
  /** Empty the form at once, ready for the next one. */
  const onAdded = (record: Added) => {
    setLast(record);
    setRound((old) => old + 1);
    window.scrollTo({ top: 0 });
    if (params.size) navigate(`/${name}/new`, { replace: true });
  };
  return (
    <Shell session={session}>
      {error && !currentData && (
        <Empty href={`/staff/${name}/`} action="Back to the list">{problem(error)}</Empty>
      )}
      {!error && !currentData && <p className="loading" role="status">Loading</p>}
      {/* A fresh copy from the server starts the form again, so saved values are what you see. */}
      {currentData && <RecordForm key={`${name}-${id}-${round}-${fulfilledTimeStamp}`} page={currentData} id={id} refreshing={isFetching} added={added} onAdded={onAdded} />}
    </Shell>
  );
}
