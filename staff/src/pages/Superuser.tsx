import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { isLow, LOW_RATE, NexusRing, Sparkline } from '../components/charts';
import { Empty, Section } from '../components/ui';
import { day, greeting, number, plural, short, time } from '../format';
import type { Session, SuperuserData } from '../types';

const ASSOCIATION = 'campus_nexus.Association';

export function Superuser({ session, data }: { session: Session; data: SuperuserData }) {
  const { money } = data;
  const { links } = session;
  const linkFor = (id: number) => links[ASSOCIATION] && `${links[ASSOCIATION]}${id}`;
  const hero = (
    <div className="split">
      <div className="lead">
        <div>
          <h1 className="greeting">{greeting()}, {session.user.first_name}</h1>
          <p>
            {plural(data.active_memberships, 'membership is', 'memberships are')} active across campus
            {data.joined_this_month > 0 && `, ${number(data.joined_this_month)} of them new this month`}.
          </p>
        </div>
        <div>
          <h2 className="small-title">Waiting for you</h2>
          {data.waiting.length === 0 && <p className="quiet-line">Nothing right now. You're up to date.</p>}
          <ul className="waiting">
            {data.waiting.map((item) => (
              <li key={item.title}>
                <Go href={item.url}>
                  <b>{number(item.count)}</b><span><strong>{item.title}</strong><small>{item.detail}</small></span><Icon name="arrow-right" size={20} />
                </Go>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="ring-side">
        {data.associations.length === 0
          ? <p className="quiet-line">Associations appear here once you add one.</p>
          : (
            <>
              <NexusRing rows={data.associations} linkFor={linkFor} />
              <p className="key"><span>Longer arm: more members</span><span><i />Under {LOW_RATE}% of fees collected</span></p>
            </>
          )}
      </div>
    </div>
  );
  return (
    <Shell session={session} hero={hero}>
      <section aria-label="Money">
        <h2 className="small-title">All money recorded, in UGX</h2>
        <div className="equation">
          <div><strong>{short(money.collected)}</strong><span>collected</span><small>{number(money.collected)}</small></div>
          <i aria-hidden="true">−</i>
          <div><strong>{short(money.spent)}</strong><span>spent</span><small>{number(money.spent)}</small></div>
          <i aria-hidden="true">=</i>
          <div className={money.in_hand < 0 ? 'result short' : 'result'}>
            <strong>{short(money.in_hand)}</strong><span>{money.in_hand < 0 ? 'overspent' : 'in hand'}</span><small>{number(money.in_hand)}</small>
          </div>
          {money.owed > 0 && <p className="owed"><strong>{short(money.owed)}</strong><span>still owed by members</span></p>}
        </div>
      </section>
      <div className="columns wide-left">
        <Section title="Largest associations" more={`All ${data.associations.length}`} href={links[ASSOCIATION]}>
          <div className="scroll">
            <table>
              <thead><tr><th>Association</th><th className="num">Members</th><th className="trend">Six-month trend</th><th className="num">Collected</th><th className="num">Rate</th></tr></thead>
              <tbody>
                {data.largest.map((row) => (
                  <tr key={row.id}>
                    <th scope="row"><Go href={linkFor(row.id)}>{row.name}</Go></th>
                    <td className="num">{number(row.members)}</td>
                    <td className="trend"><Sparkline values={row.trend} low={isLow(row.rate)} /></td>
                    <td className="num">{short(row.collected)}</td>
                    <td className={isLow(row.rate) ? 'num rate low' : 'num rate'}>{row.rate === null ? 'Not billed' : `${row.rate}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
        <Section title="Just now" more="Audit log" href={links['campus_nexus.AuditLog']}>
          {data.activity.length === 0 && <Empty>Nothing has been recorded yet. Payments, approvals and changes show up here.</Empty>}
          <ol className="activity">
            {data.activity.map((entry) => (
              <li key={entry.id} className={entry.amount ? 'money' : undefined}>
                <strong>{entry.who}</strong> {entry.what}{entry.amount && ` of UGX ${number(Number(entry.amount))}`}
                <small>{[entry.where, day(entry.at) === 'Today' ? time(entry.at) : day(entry.at)].filter(Boolean).join(', ')}</small>
              </li>
            ))}
          </ol>
        </Section>
      </div>
    </Shell>
  );
}
