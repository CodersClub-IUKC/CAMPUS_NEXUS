import { Switch } from '@mui/material';
import { useState } from 'react';
import { useDispatch } from 'react-redux';
import { notify, problem, usePermissionsQuery, useSetPermissionMutation } from '../api';
import { Confirm } from '../components/Confirm';
import { Shell } from '../components/Shell';
import { Empty, Section } from '../components/ui';
import { day, number, plural, time } from '../format';
import type { Ability, Permissions, Session } from '../types';

const ABILITIES: [Ability, string][] = [['view', 'See'], ['add', 'Add'], ['change', 'Change'], ['delete', 'Delete']];
const word = (ability: Ability | null) => ABILITIES.find(([key]) => key === ability)?.[1].toLowerCase() ?? '';

function Change({ change }: { change: Permissions['changes'][number] }) {
  return (
    <li>
      <strong>{change.who}</strong>{' '}
      {change.kind === 'reset'
        ? <>gave the {change.role} role its usual access back</>
        : <>turned <strong>{change.kind}</strong> “{word(change.action)}” for {change.what.toLowerCase()}, {change.role} role</>}
      <small>{day(change.at)}, {time(change.at)}</small>
    </li>
  );
}

export function Settings({ session }: { session: Session }) {
  const { data, error } = usePermissionsQuery(undefined, { refetchOnMountOrArgChange: true });
  const [save, { isLoading, originalArgs }] = useSetPermissionMutation();
  const [at, setAt] = useState(0);
  const [resetting, setResetting] = useState(false);
  const dispatch = useDispatch();
  const role = data?.roles[at];
  const change = async (args: Parameters<typeof save>[0]) => {
    const result = await save(args);
    if (result.error) dispatch(notify([{ kind: 'error', text: problem(result.error) }]));
  };
  return (
    <Shell session={session}>
      <div className="page-head"><div>
        <h1>Settings</h1>
        <p>Choose what each role can do. A change works straight away for everyone with that role.</p>
      </div></div>
      {error && <Empty>{problem(error)}</Empty>}
      {!data && !error && <p className="loading" role="status">Loading</p>}
      {data && role && (
        <div className="columns wide-left settings">
          <section aria-label="Permissions">
            <div className="role-tabs" role="tablist" aria-label="Role">
              {data.roles.map((item, i) => (
                <button key={item.key} type="button" role="tab" id={`role-${item.key}`} aria-selected={i === at} aria-controls="role-panel" onClick={() => setAt(i)}>
                  {item.label}<small>{plural(item.people, 'person', 'people')}{item.off > 0 && `, ${number(item.off)} off`}</small>
                </button>
              ))}
            </div>
            <div id="role-panel" role="tabpanel" aria-labelledby={`role-${role.key}`}>
              <table className="switches">
                <thead><tr><th>Section</th>{ABILITIES.map(([key, label]) => <th key={key}>{label}</th>)}</tr></thead>
                <tbody>
                  {role.sections.map((section) => (
                    <tr key={section.key}>
                      <th scope="row">{section.label}</th>
                      {ABILITIES.map(([key, label]) => {
                        const on = section.switches[key];
                        if (on === undefined) return <td key={key} />;
                        // Nothing else is possible in a section that can't be seen.
                        const hidden = key !== 'view' && section.switches.view === false;
                        const saving = isLoading && originalArgs?.section === section.key && originalArgs.action === key;
                        return (
                          <td key={key} data-label={label}>
                            <Switch
                              checked={saving ? !on : on && !hidden} disabled={hidden || isLoading}
                              slotProps={{ input: { 'aria-label': `${role.label} can ${label.toLowerCase()} ${section.label.toLowerCase()}` } }}
                              onChange={(event) => change({ role: role.key, section: section.key, action: key, on: event.target.checked ? '1' : '0' })}
                            />
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              {role.off > 0 && <button type="button" className="button quiet" onClick={() => setResetting(true)}>Turn everything back on</button>}
            </div>
          </section>
          <div>
            <Section title="Good to know">
              <ul className="know">
                <li>A gap means it was never part of that role, so it can’t be turned on here.</li>
                <li>Roles that work within one association still only see their own.</li>
                <li>Superusers can always do everything, so you can’t lock yourself out.</li>
              </ul>
            </Section>
            <Section title="Latest changes">
              {data.changes.length === 0 && <Empty>No permission has been changed yet.</Empty>}
              <ol className="activity">{data.changes.map((item) => <Change key={item.id} change={item} />)}</ol>
            </Section>
          </div>
        </div>
      )}
      {resetting && role && (
        <Confirm
          question={{ title: `Turn everything back on for ${role.label}?`, body: `${plural(role.off, 'switch goes', 'switches go')} back on, and the role has its usual access again.`, confirm: 'Turn back on' }}
          busy={isLoading} onCancel={() => setResetting(false)} onConfirm={async () => { await change({ role: role.key, reset: '1' }); setResetting(false); }}
        />
      )}
    </Shell>
  );
}
