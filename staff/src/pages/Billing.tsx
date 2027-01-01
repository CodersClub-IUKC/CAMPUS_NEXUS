import { MenuItem, TextField } from '@mui/material';
import { useSearchParams } from 'react-router-dom';
import { problem, useBillingQuery } from '../api';
import { Go } from '../components/Go';
import { Shell } from '../components/Shell';
import { Empty, Section } from '../components/ui';
import { number, plural, short } from '../format';
import type { Session } from '../types';

export function Billing({ session }: { session: Session }) {
  const [params, setParams] = useSearchParams();
  const chosen = params.get('association') ?? '';
  const { currentData: data, error } = useBillingQuery(chosen);
  const totals = data?.totals;
  const expected = totals ? totals.due - totals.waived : 0;
  return (
    <Shell session={session}>
      <div className="page-head">
        <div><h1>Billing report</h1><p>Bills that are active now, in UGX</p></div>
        {data && data.associations.length > 0 && (
          <TextField select size="small" label="Association" value={chosen} className="wide-select" onChange={(event) => setParams(event.target.value ? { association: event.target.value } : {})}>
            <MenuItem value="">All associations</MenuItem>
            {data.associations.map((row) => <MenuItem key={row.id} value={String(row.id)}>{row.name}</MenuItem>)}
          </TextField>
        )}
      </div>
      {error && <Empty>{problem(error)}</Empty>}
      {!error && !data && <p className="loading" role="status">Loading</p>}
      {data && totals && data.bills.length === 0 && <Empty href={data.can_open ? '/staff/bill/' : undefined} action="Open bills">There are no active bills{data.association && ` for ${data.association.name}`}.</Empty>}
      {data && totals && data.bills.length > 0 && (
        <>
          <section className="billing-total" aria-label="Totals">
            <strong>{short(totals.collected)}</strong><span>collected of {short(expected)} expected</span>
            <div className="meter" role="img" aria-label={`${expected ? Math.round((totals.collected / expected) * 100) : 100}% collected`}><i style={{ width: `${expected ? Math.min(100, (totals.collected / expected) * 100) : 100}%` }} /></div>
            <p>{number(totals.left)} still to collect{totals.waived > 0 && `. ${number(totals.waived)} was waived`}.</p>
          </section>
          <div className="columns wide-left">
            <Section title={plural(data.bills.length, 'active bill')}>
              <div className="scroll">
                <table>
                  <thead><tr><th>Bill</th><th className="num">Members</th><th className="num">Collected</th><th className="num">Left</th></tr></thead>
                  <tbody>
                    {data.bills.map((bill) => (
                      <tr key={bill.id}>
                        <th scope="row">{data.can_open ? <Go href={`/staff/bill/${bill.id}`}>{bill.title}</Go> : bill.title}{!data.association && <small>{bill.association}</small>}</th>
                        <td className="num">{number(bill.members)}</td><td className="num">{number(bill.collected)}</td><td className="num">{number(bill.left)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Section>
            <Section title="Who still owes" note={data.owing_count > data.owing.length ? `The ${data.owing.length} largest of ${number(data.owing_count)}.` : undefined}>
              {data.owing.length === 0 && <Empty>Nobody owes anything on these bills.</Empty>}
              <ul className="rows receipts">
                {data.owing.map((row) => <li key={row.id}><div><strong>{row.member}</strong><small>{row.bill}</small></div><b>{number(row.left)}</b></li>)}
              </ul>
            </Section>
          </div>
        </>
      )}
    </Shell>
  );
}
