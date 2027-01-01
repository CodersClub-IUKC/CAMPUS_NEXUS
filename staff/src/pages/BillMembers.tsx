import { Checkbox } from '@mui/material';
import { useState } from 'react';
import { useDispatch } from 'react-redux';
import { useNavigate, useParams } from 'react-router-dom';
import { notify, problem, useBillMembersQuery, useRunActionMutation } from '../api';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { Empty } from '../components/ui';
import { number, plural } from '../format';
import type { Session } from '../types';

/** Choose which members a bill goes to. */
export function BillMembers({ session }: { session: Session }) {
  const { id = '' } = useParams();
  const { data, error } = useBillMembersQuery(id);
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [term, setTerm] = useState('');
  const [run, { isLoading }] = useRunActionMutation();
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const words = term.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (data?.members ?? []).filter((member) => words.every((word) => `${member.name} ${member.number}`.toLowerCase().includes(word)));
  const all = shown.length > 0 && shown.every((member) => chosen.has(member.id));
  const toggle = (ids: number[], on: boolean) => setChosen((old) => { const next = new Set(old); ids.forEach((one) => (on ? next.add(one) : next.delete(one))); return next; });
  const save = async () => {
    const body = new FormData();
    chosen.forEach((one) => body.append('members', String(one)));
    const result = await run({ name: 'bill', path: `${id}/members/`, body });
    dispatch(notify(result.data?.messages ?? [{ kind: 'error', text: problem(result.error) }]));
    if (result.data) navigate(`/bill/${id}`);
  };
  return (
    <Shell session={session}>
      <div className="page-head"><div>
        <p><Go className="back" href={`/staff/bill/${id}`}><Icon name="arrow-left" size={16} />{data?.bill ?? 'Bill'}</Go></p>
        <h1>Choose members to bill</h1>
        {data && <p>Each one is billed UGX {number(data.amount)}.</p>}
      </div></div>
      {error && <Empty>{problem(error)}</Empty>}
      {data && data.members.length === 0 && <Empty>Every active member already has this bill.</Empty>}
      {data && data.members.length > 0 && (
        <>
          <div className="list-tools"><label className="list-search"><Icon name="search" /><input type="search" value={term} onChange={(event) => setTerm(event.target.value)} placeholder="Find a member" aria-label="Find a member" /></label></div>
          <ul className="pick-list">
            <li><label><Checkbox checked={all} onChange={() => toggle(shown.map((member) => member.id), !all)} /><strong>{words.length ? `All ${shown.length} found` : `All ${shown.length}`}</strong></label></li>
            {shown.map((member) => <li key={member.id}><label><Checkbox checked={chosen.has(member.id)} onChange={() => toggle([member.id], !chosen.has(member.id))} /><span>{member.name}<small>{member.number}</small></span></label></li>)}
          </ul>
          <div className="save-bar floating"><button type="button" className="button solid" disabled={!chosen.size || isLoading} onClick={save}>{isLoading ? 'Saving' : `Bill ${plural(chosen.size, 'member')}`}</button><Go className="button quiet" href={`/staff/bill/${id}`}>Cancel</Go></div>
        </>
      )}
    </Shell>
  );
}
