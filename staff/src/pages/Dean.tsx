import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { CollectionSpread, FacultyStrip, MoneyFlow, usePhone } from '../components/charts';
import { ButtonLink, Empty, EventDates, Section } from '../components/ui';
import { number, plural } from '../format';
import type { DeanData, Session } from '../types';

export function Dean({ session, data }: { session: Session; data: DeanData }) {
  const phone = usePhone();
  const { money, associations } = data;
  const links = session.links;
  const list = links['campus_nexus.Association'];
  const most = [...associations].sort((a, b) => b.owed - a.owed)[0];
  const exports = session.navigation.flatMap((group) => [...group.items, ...group.more]).find((item) => item.icon === 'file-down');
  return (
    <Shell session={session}>
      <div className="headline">
        <h1>
          {!money ? `${number(data.members)} members in ${plural(associations.length, 'association')}.` : money.rate === null ? 'No fees have been billed yet.' : `${money.rate}% of fees are in.`}{' '}
          {money && most?.owed > 0 && <span>{most.name} has the most still to collect.</span>}
          {money?.rate === 100 && <span>Nobody owes anything.</span>}
        </h1>
        <div className="headline-side">
          <span className="view-only"><Icon name="eye" />View only</span>
          {exports && <ButtonLink href={exports.url} icon="file-down" kind="solid">Export data</ButtonLink>}
        </div>
      </div>
      {money && <Section title="Where the money went, in UGX">
        {money.billed + money.collected + money.spent === 0
          ? <Empty>The money picture appears once associations start billing members.</Empty>
          : <MoneyFlow money={money} />}
      </Section>}
      {money && <Section
        title="How much each association has collected" more={`All ${associations.length}`} href={list}
        note={phone ? 'Lowest first.' : 'Bigger circles have more members. Point at a circle to see its name.'}
      >
        {associations.some((row) => row.rate !== null)
          ? <CollectionSpread rows={associations} linkFor={(id) => list && `${list}${id}`} />
          : <Empty>Associations appear here once they have billed someone.</Empty>}
      </Section>}
      <div className="columns wide-left">
        <Section title={`${number(data.members)} members, by faculty`} more="All members" href={links['campus_nexus.Member']}>
          {data.faculties.length ? <FacultyStrip rows={data.faculties} /> : <Empty>No members have a faculty yet.</Empty>}
          {data.without_faculty > 0 && data.faculties.length > 0 && <p className="strip-note">{plural(data.without_faculty, 'member has', 'members have')} no faculty set.</p>}
        </Section>
        <Section title="Coming up" more="All events" href={links['campus_nexus.Event']}>
          {data.events.length ? <EventDates events={data.events} /> : <Empty>No events are planned.</Empty>}
        </Section>
      </div>
    </Shell>
  );
}
