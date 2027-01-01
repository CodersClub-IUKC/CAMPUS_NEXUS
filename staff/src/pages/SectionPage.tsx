import { Checkbox, MenuItem, Pagination, TextField } from '@mui/material';
import { useEffect, useState } from 'react';
import { useDispatch } from 'react-redux';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { notify, problem, useRunActionMutation, useSectionQuery, useSendRemindersMutation } from '../api';
import { Cell, isNumeric } from '../components/Cell';
import { Confirm } from '../components/Confirm';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { Empty } from '../components/ui';
import { number, plural } from '../format';
import type { Action, SectionList, Session } from '../types';

export const ADD_LABEL: Record<string, string> = { payment: 'Record payment', expense: 'Record expense' };

function Filters({ filters }: { filters: SectionList['filters'] }) {
  const navigate = useNavigate();
  return (
    <>
      {filters.filter((filter) => filter.choices.length > 1).map((filter) => {
        const at = Math.max(0, filter.choices.findIndex((choice) => choice.selected));
        return (
          <TextField
            key={filter.title} select size="small" label={filter.title[0].toUpperCase() + filter.title.slice(1)} value={at} className={at > 0 ? 'filter on' : 'filter'}
            onChange={(event) => navigate({ search: filter.choices[Number(event.target.value)].query })}
          >
            {filter.choices.map((choice, i) => <MenuItem key={choice.query} value={i}>{choice.label}</MenuItem>)}
          </TextField>
        );
      })}
    </>
  );
}

function ListSearch({ title }: { title: string }) {
  const [params, setParams] = useSearchParams();
  const current = params.get('q') ?? '';
  const [text, setText] = useState(current);
  useEffect(() => setText(current), [current]);
  useEffect(() => {
    if (text.trim() === current) return;
    const timer = setTimeout(() => {
      setParams((old) => {
        old.delete('p');
        if (text.trim()) old.set('q', text.trim()); else old.delete('q');
        return old;
      }, { replace: true });
    }, 300);
    return () => clearTimeout(timer);
  }, [text, current, setParams]);
  return (
    <label className="list-search">
      <Icon name="search" />
      <input type="search" value={text} placeholder={`Find in ${title.toLowerCase()}`} aria-label={`Find in ${title.toLowerCase()}`} onChange={(event) => setText(event.target.value)} />
    </label>
  );
}

function SortHeader({ column, data }: { column: SectionList['columns'][number]; data: SectionList }) {
  const [, setParams] = useSearchParams();
  if (column.sort === null) return <>{column.label}</>;
  const now = data.ordering[column.sort];
  return (
    <button
      type="button" className={now ? `sort ${now}` : 'sort'}
      onClick={() => setParams((old) => { old.delete('p'); old.set('o', `${now === 'asc' ? '-' : ''}${column.sort}`); return old; })}
    >
      {column.label}
    </button>
  );
}

export function SectionPage({ session }: { session: Session }) {
  const { section: name = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const search = params.size ? `?${params}` : '';
  const { data, currentData, error, isFetching } = useSectionQuery({ name, search });
  const shown = data?.section.name === name ? data : undefined;
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [asking, setAsking] = useState<Action | null>(null);
  const [run, { isLoading: busy }] = useRunActionMutation();
  const [reminding, setReminding] = useState<'overdue' | 'due_soon' | null>(null);
  const [sendReminders, { isLoading: sending }] = useSendRemindersMutation();
  useEffect(() => setChosen(new Set()), [name, search]);

  if (!shown) {
    return (
      <Shell session={session}>
        {error
          ? <div className="message" role="alert"><h1>This list didn't open</h1><p>{problem(error)}</p></div>
          : <p className="loading" role="status">Loading</p>}
      </Shell>
    );
  }
  const { section, rows, columns, actions } = shown;
  const withActions = actions.length > 0 && rows.length > 0;
  // The first column that isn't a picture is what people click.
  const ours = session.association?.name;
  const lead = Math.max(0, columns.findIndex((column) => !/photo|logo|thumb|preview|image/.test(column.name)));
  const pictures = lead > 0;
  // People are listed by full name, not by two half names.
  const surname = columns[lead]?.name === 'first_name' ? columns.findIndex((column) => column.name === 'last_name') : -1;
  const columnsShown = columns.map((column, i) => ({ column: i === lead && surname > 0 ? { ...column, label: 'Name' } : column, i }))
    .filter(({ i }) => i >= lead && i !== surname)
    // Everything an association admin sees is their own association's.
    .filter(({ column, i }) => i === lead || !ours || column.name !== 'association');
  const toggle = (id: number) => setChosen((old) => { const next = new Set(old); if (!next.delete(id)) next.add(id); return next; });
  const begin = (action: Action) => {
    if (action.page) navigate(`/${name}/${[...chosen][0]}/${action.page}`);
    else setAsking(action);
  };
  const remind = async () => {
    const result = await sendReminders(reminding!);
    dispatch(notify(result.data?.messages ?? [{ kind: 'error', text: problem(result.error) }]));
    setReminding(null);
  };
  const finish = async (reason: string) => {
    const body = new FormData();
    body.append('action', asking!.name);
    chosen.forEach((id) => body.append('id', String(id)));
    if (reason) body.append('reason', reason);
    const result = await run({ name, path: 'action/', body });
    dispatch(notify(result.data?.messages ?? [{ kind: 'error', text: problem(result.error) }]));
    setAsking(null);
    if (result.data) setChosen(new Set());
  };
  const narrowed = shown.filtered || params.has('q');
  return (
    <Shell session={session}>
      <div className="page-head">
        <div>
          <h1>{section.title}</h1>
          <p>{narrowed ? `${number(shown.count)} of ${number(shown.total)}` : number(shown.total)}</p>
        </div>
        {name === 'charge' && (
          <div className="buttons">
            <button type="button" className="button quiet" onClick={() => setReminding('due_soon')}>Remind: due in 3 days</button>
            <button type="button" className="button quiet" onClick={() => setReminding('overdue')}>Remind: overdue</button>
          </div>
        )}
        {section.can_add && <Go className="button solid" href={`/staff/${name}/new`}><Icon name="plus" />{ADD_LABEL[name] ?? `Add ${section.one}`}</Go>}
      </div>
      <div className="list-tools">
        {shown.searchable && <ListSearch key={name} title={section.title} />}
        <Filters filters={shown.filters.filter((filter) => !ours || filter.title !== 'association')} />
        {narrowed && <button type="button" className="more" onClick={() => setParams({})}>Clear all</button>}
      </div>
      {rows.length === 0
        ? (
          <Empty href={narrowed ? undefined : section.can_add ? `/staff/${name}/new` : undefined} action={ADD_LABEL[name] ?? `Add ${section.one}`}>
            {narrowed ? 'Nothing matches. Try fewer filters or another word.' : `There are no ${section.title.toLowerCase()} yet.`}
          </Empty>
        )
        : (
          <div className={isFetching && !currentData ? 'scroll stale' : 'scroll'}>
            <table className="list">
              <thead>
                <tr>
                  {withActions && (
                    <th className="pick">
                      <Checkbox
                        slotProps={{ input: { 'aria-label': 'Choose every row on this page' } }} checked={chosen.size === rows.length} indeterminate={chosen.size > 0 && chosen.size < rows.length}
                        onChange={() => setChosen(chosen.size === rows.length ? new Set() : new Set(rows.map((row) => row.id)))}
                      />
                    </th>
                  )}
                  {columnsShown.map(({ column, i }) => (
                    <th key={column.name} className={isNumeric(rows.find((row) => row.cells[i].type !== 'empty')?.cells[i]) ? 'num' : undefined} aria-sort={column.sort !== null && shown.ordering[column.sort] ? (shown.ordering[column.sort] === 'asc' ? 'ascending' : 'descending') : undefined}>
                      <SortHeader column={column} data={shown} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className={chosen.has(row.id) ? 'chosen' : undefined}>
                    {withActions && <td className="pick"><Checkbox slotProps={{ input: { 'aria-label': `Choose ${row.name}` } }} checked={chosen.has(row.id)} onChange={() => toggle(row.id)} /></td>}
                    {columnsShown.map(({ column, i }) => (i === lead
                      ? (
                        <th key={column.name} scope="row">
                          <Go href={`/staff/${name}/${row.id}`} className="lead-link">
                            {pictures && (row.cells[0].type === 'image' ? <Cell cell={row.cells[0]} /> : <span className="thumb" aria-hidden="true">{row.name[0]}</span>)}
                            {row.cells[i].type === 'empty' ? row.name : <Cell cell={row.cells[i]} ours={ours} />}{surname > 0 && <> <Cell cell={row.cells[surname]} /></>}
                          </Go>
                        </th>
                      )
                      : <td key={column.name} data-label={column.label} className={[isNumeric(row.cells[i]) && 'num', row.cells[i].type === 'text' && 'words', row.cells[i].type === 'empty' && 'blank'].filter(Boolean).join(' ')}><Cell cell={row.cells[i]} ours={ours} /></td>))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      {shown.pages > 1 && (
        <Pagination
          className="pages" page={shown.page} count={shown.pages} shape="rounded"
          onChange={(_event, page) => { setParams((old) => { old.set('p', String(page)); return old; }); window.scrollTo({ top: 0 }); }}
        />
      )}
      {chosen.size > 0 && (
        <div className="selection" role="region" aria-label="Chosen rows">
          <strong>{plural(chosen.size, 'row')} chosen</strong>
          {actions.map((action) => (
            <button key={action.name} type="button" className={action.danger ? 'button line' : 'button bright'} disabled={Boolean(action.page) && chosen.size > 1} title={action.page && chosen.size > 1 ? 'Choose one row for this' : undefined} onClick={() => begin(action)}>{action.label}</button>
          ))}
          <button type="button" className="button plain" onClick={() => setChosen(new Set())}>Clear</button>
        </div>
      )}
      {reminding && (
        <Confirm
          question={{
            title: reminding === 'overdue' ? 'Email everyone who is overdue?' : 'Email everyone due in the next 3 days?',
            body: 'This covers subscription fees that are not fully paid. Each member gets one email.', confirm: 'Send emails',
          }}
          busy={sending} onCancel={() => setReminding(null)} onConfirm={remind}
        />
      )}
      {asking && (
        <Confirm
          question={{
            title: `${asking.label}: ${plural(chosen.size, chosen.size === 1 ? section.one : section.title.toLowerCase(), section.title.toLowerCase())}?`,
            body: asking.name === 'delete_selected' ? "This can't be undone. Records linked to them may be deleted too." : asking.confirm,
            confirm: asking.label, danger: asking.danger, reason: asking.reason,
          }}
          busy={busy} onCancel={() => setAsking(null)} onConfirm={finish}
        />
      )}
    </Shell>
  );
}
