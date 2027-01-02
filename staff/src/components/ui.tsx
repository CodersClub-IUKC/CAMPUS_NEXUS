import dayjs from 'dayjs';
import type { ReactNode } from 'react';
import { time } from '../format';
import { usePoster } from './poster';
import type { EventRow } from '../types';
import { Go } from './Go';
import { Icon } from './Icon';

export function More({ href, children }: { href?: string; children: ReactNode }) {
  if (!href) return null;
  return <Go className="more" href={href}>{children}<Icon name="arrow-right" size={16} /></Go>;
}

export function Section({ title, more, href, note, className = '', children }: {
  title: string; more?: string; href?: string; note?: ReactNode; className?: string; children: ReactNode;
}) {
  return (
    <section className={className} aria-label={title}>
      <div className="section-head"><h2>{title}</h2>{more && <More href={href}>{more}</More>}</div>
      {note && <p className="note">{note}</p>}
      {children}
    </section>
  );
}

export function ButtonLink({ href, icon, kind = 'solid', children }: {
  href: string; icon: string; kind?: 'solid' | 'line' | 'bright'; children: ReactNode;
}) {
  return <Go className={`button ${kind}`} href={href}><Icon name={icon} />{children}</Go>;
}

/** What to show instead of an empty list: why it is empty, and the next step. */
export function Empty({ children, href, action }: { children: ReactNode; href?: string; action?: string }) {
  return <div className="empty"><p>{children}</p>{href && action && <More href={href}>{action}</More>}</div>;
}

function EventThumb({ event }: { event: EventRow }) {
  const poster = usePoster(event.poster);
  return poster && <img className="event-thumb" {...poster} alt="" />;
}

export function EventDates({ events, showAssociation = true }: { events: EventRow[]; showAssociation?: boolean }) {
  return (
    <ul className="rows">
      {events.map((event) => (
        <li key={event.id} className="date-row">
          <span className="date">{dayjs(event.date).format('D MMM')}</span>
          <div>
            <Go href={event.url}><strong>{event.title}</strong></Go>
            <small>
              {showAssociation ? event.association : `${event.venue}, ${time(event.date)}`}
              {event.registered > 0 && `, ${event.registered} registered`}
            </small>
          </div>
          <EventThumb event={event} />
        </li>
      ))}
    </ul>
  );
}

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).map((word) => word[0]).slice(0, 2).join('').toUpperCase();
