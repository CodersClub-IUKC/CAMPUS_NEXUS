import { MenuItem, TextField } from '@mui/material';
import dayjs from 'dayjs';
import { useState, type FormEvent } from 'react';
import { saveErrors, useAudiencesQuery, useDraftAnnouncementMutation } from '../api';
import { Art, kindOf, POSTER } from '../components/art';
import { usePoster } from '../components/poster';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { ButtonLink, Empty, initials, More, Section } from '../components/ui';
import { countdown, day, plural, time } from '../format';
import type { EventRow, GuildData, Session } from '../types';

const AUDIENCES = [['all', 'Everyone'], ['faculty', 'One faculty'], ['association', 'One association']] as const;

function NextEvent({ event, session }: { event?: EventRow; session: Session }) {
  const add = session.can_add.Event && session.links['campus_nexus.Event'];
  const announce = session.can_add.Announcement && session.links['campus_nexus.Announcement'];
  const poster = usePoster(event?.poster);
  if (!event) {
    return (
      <div className="billboard" style={{ background: POSTER.guild[0], color: '#fff' }}>
        <div className="billboard-text">
          <div><p>Nothing on the calendar</p><h1>What should campus look forward to?</h1></div>
          {add && <div className="buttons"><ButtonLink href={`${add}new`} icon="calendar-days" kind="bright">Add an event</ButtonLink></div>}
        </div>
        <div className="billboard-art small" aria-hidden="true"><Art kind="guild" /></div>
      </div>
    );
  }
  const kind = kindOf(event.title);
  return (
    <div className="billboard" style={{ background: POSTER[kind][0], color: POSTER[kind][1] }}>
      <div className="billboard-text">
        <div>
          <p>{dayjs(event.date).format('dddd D MMMM')}, {event.venue}</p>
          <h1>{event.title} <span>{countdown(event.date)}</span></h1>
        </div>
        <div className="buttons">
          <Go className="button ink" href={event.url}><Icon name="calendar-days" />Open event</Go>
          {announce && <Go className="button outline" href={`${announce}new?title=${encodeURIComponent(event.title)}`}><Icon name="megaphone" />Announce it</Go>}
        </div>
      </div>
      {poster
        ? <div className="billboard-art photo"><img {...poster} alt={`Poster for ${event.title}`} /></div>
        : <div className={kind === 'vote' ? 'billboard-art' : 'billboard-art small'} aria-hidden="true"><Art kind={kind} /></div>}
    </div>
  );
}

function Poster({ event }: { event: EventRow }) {
  const kind = kindOf(event.title);
  const poster = usePoster(event.poster);
  return (
    <Go className="poster" href={event.url} style={{ background: POSTER[kind][0], color: POSTER[kind][1] }}>
      <b>{dayjs(event.date).format('ddd D MMM')}</b>
      <div aria-hidden="true">{poster ? <img {...poster} alt="" /> : <Art kind={kind} />}</div>
      <span><strong>{event.title}</strong><small>{event.association}</small></span>
    </Go>
  );
}

export function Composer() {
  const [form, setForm] = useState({ title: '', message: '', audience: 'all', faculty: '', association: '' });
  const [save, { data: saved, error, isLoading, reset }] = useDraftAnnouncementMutation();
  const targeted = form.audience !== 'all';
  const { data: targets } = useAudiencesQuery(undefined, { skip: !targeted });
  const errors = error ? saveErrors(error) : {};
  const set = (name: string, value: string) => { setForm({ ...form, [name]: value }); if (error || saved) reset(); };
  const field = form.audience as 'faculty' | 'association';
  const options = form.audience === 'faculty' ? targets?.faculties : targets?.associations;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const { title, message, audience } = form;
    const result = await save({ title, message, audience, ...(targeted && { [field]: form[field] }) });
    if (result.data) setForm({ title: '', message: '', audience: 'all', faculty: '', association: '' });
  };
  const other = Object.entries(errors).filter(([name]) => !['title', 'message', field].includes(name)).flatMap(([, messages]) => messages);
  return (
    <form className="composer" onSubmit={submit}>
      <h3>Tell campus something</h3>
      <TextField label="Headline" required fullWidth value={form.title} onChange={(e) => set('title', e.target.value)} error={Boolean(errors.title)} helperText={errors.title?.[0]} slotProps={{ htmlInput: { maxLength: 200 } }} />
      <TextField label="Message" required fullWidth multiline minRows={2} value={form.message} onChange={(e) => set('message', e.target.value)} error={Boolean(errors.message)} helperText={errors.message?.[0]} />
      <div className="composer-row">
        <div className="choices" role="group" aria-label="Who is it for?">
          {AUDIENCES.map(([value, label]) => (
            <button key={value} type="button" aria-pressed={form.audience === value} onClick={() => set('audience', value)}>{label}</button>
          ))}
        </div>
        <button type="submit" className="button solid" disabled={isLoading}><Icon name="file-text" />{isLoading ? 'Saving' : 'Save draft'}</button>
      </div>
      {targeted && (
        <TextField
          select required fullWidth label={form.audience === 'faculty' ? 'Faculty' : 'Association'} value={options ? form[field] : ''}
          onChange={(e) => set(field, e.target.value)} error={Boolean(errors[field])} helperText={errors[field]?.[0]}
        >
          {(options ?? []).map((option) => <MenuItem key={option.id} value={String(option.id)}>{option.name}</MenuItem>)}
        </TextField>
      )}
      {other.map((message) => <p key={message} className="form-error" role="alert">{message}</p>)}
      {saved && <p className="form-done" role="status">Draft saved. Nobody sees it until you publish it. <More href={saved.url}>Check and publish</More></p>}
    </form>
  );
}

export function Guild({ session, data }: { session: Session; data: GuildData }) {
  const { links } = session;
  const [next, ...later] = data.events;
  return (
    <Shell session={session}>
      <NextEvent event={next} session={session} />
      {later.length > 0 && (
        <Section title="Also coming up" more="All events" href={links['campus_nexus.Event']}>
          <div className="posters">{later.map((event) => <Poster key={event.id} event={event} />)}</div>
        </Section>
      )}
      <div className="columns wide-left">
        <Section title="Announcements" more={`All ${data.announcement_count}`} href={links['campus_nexus.Announcement']}>
          {session.can_add.Announcement && <Composer />}
          <ul className="rows notices">
            {data.announcements.map((item) => (
              <li key={item.id}>
                <div><strong>{item.title}</strong><small>{item.audience}, {day(item.at).replace(/^(Today|Yesterday)$/, (word) => word.toLowerCase())}{day(item.at) === 'Today' && ` at ${time(item.at)}`}</small></div>
                {item.published ? <span className="published">Published</span> : <More href={item.url}>Finish draft</More>}
              </li>
            ))}
          </ul>
        </Section>
        <Section title={data.cabinet ? `Your cabinet, ${data.cabinet.year}` : 'Your cabinet'} more="Manage" href={links['campus_nexus.GuildCabinet']}>
          {data.executives.length === 0
            ? <Empty>No executives yet. Add the cabinet so campus knows who speaks for them.</Empty>
            : (
              <ul className="people">
                {data.executives.map((person, index) => (
                  <li key={person.id}>
                    {person.photo ? <img src={person.photo} alt="" /> : <span aria-hidden="true" className={`portrait tone-${index % 4}`}>{initials(person.name)}</span>}
                    <div><strong>{person.name}</strong><small>{person.position}</small></div>
                  </li>
                ))}
              </ul>
            )}
          <p className="speaks">The Guild speaks for <strong>{plural(data.members, 'member')}</strong> in <strong>{plural(data.associations, 'association')}</strong>.</p>
        </Section>
      </div>
    </Shell>
  );
}
