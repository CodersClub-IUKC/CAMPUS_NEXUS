import dayjs, { type Dayjs } from 'dayjs';
import { useSearchParams } from 'react-router-dom';
import { problem, useCalendarQuery } from '../api';
import { usePhone } from '../components/charts';
import { kindOf, POSTER } from '../components/art';
import { usePoster } from '../components/poster';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { Empty } from '../components/ui';
import { time } from '../format';
import type { EventRow, Session } from '../types';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function Entry({ event, full }: { event: EventRow; full?: boolean }) {
  const kind = kindOf(event.title);
  const poster = usePoster(full ? event.poster : null);
  return (
    <Go className="entry" href={event.url} style={{ background: POSTER[kind][0], color: POSTER[kind][1] }} title={`${event.title}, ${time(event.date)}, ${event.venue}`}>
      {poster && <img {...poster} alt="" />}
      <strong>{event.title}</strong><small>{time(event.date)}{full && `, ${event.venue}, ${event.association}`}</small>
    </Go>
  );
}

export function Calendar({ session }: { session: Session }) {
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const asked = dayjs(`${params.get('month') ?? ''}-01`);
  const month = (params.get('month') && asked.isValid() ? asked : dayjs()).startOf('month');
  const first = month.subtract((month.day() + 6) % 7, 'day');
  const weeks = Math.ceil((((month.day() + 6) % 7) + month.daysInMonth()) / 7);
  const days: Dayjs[] = Array.from({ length: weeks * 7 }, (_, i) => first.add(i, 'day'));
  const { currentData: data, error } = useCalendarQuery({ from: first.toISOString(), to: first.add(weeks * 7, 'day').toISOString() });
  const on = (day: Dayjs) => (data?.events ?? []).filter((event) => dayjs(event.date).isSame(day, 'day'));
  const go = (to: Dayjs) => setParams({ month: to.format('YYYY-MM') });
  const busy = days.filter((day) => day.isSame(month, 'month') && on(day).length > 0);
  return (
    <Shell session={session}>
      <div className="page-head">
        <h1>{month.format('MMMM YYYY')}</h1>
        <div className="buttons">
          <button type="button" className="icon-button plain" aria-label="Month before" onClick={() => go(month.subtract(1, 'month'))}><Icon name="arrow-left" /></button>
          <button type="button" className="button quiet" onClick={() => go(dayjs())}>This month</button>
          <button type="button" className="icon-button plain" aria-label="Next month" onClick={() => go(month.add(1, 'month'))}><Icon name="arrow-right" /></button>
          {data?.can_add && <Go className="button solid" href="/staff/event/new"><Icon name="plus" />Add event</Go>}
        </div>
      </div>
      {error && <Empty>{problem(error)}</Empty>}
      {!error && phone && (
        <>
          {data && busy.length === 0 && <Empty>No events this month.</Empty>}
          <ol className="agenda">
            {busy.map((day) => <li key={day.format('D')}><h2>{day.format('ddd D')}</h2><div>{on(day).map((event) => <Entry key={event.id} event={event} full />)}</div></li>)}
          </ol>
        </>
      )}
      {!error && !phone && (
        <table className="month">
          <thead><tr>{WEEKDAYS.map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
          <tbody>
            {Array.from({ length: weeks }, (_, week) => (
              <tr key={week}>
                {days.slice(week * 7, week * 7 + 7).map((day) => (
                  <td key={day.format()} className={[!day.isSame(month, 'month') && 'outside', day.isSame(dayjs(), 'day') && 'today'].filter(Boolean).join(' ')}>
                    <span className="day" aria-label={day.format('D MMMM')}>{day.date()}</span>
                    {on(day).map((event) => <Entry key={event.id} event={event} />)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Shell>
  );
}
