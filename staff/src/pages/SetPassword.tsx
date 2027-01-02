import { useState, type FormEvent } from 'react';
import { useParams } from 'react-router-dom';
import { problem, saveErrors, useRecordQuery, useRunActionMutation } from '../api';
import { Go } from '../components/Go';
import { Icon } from '../components/Icon';
import { Shell } from '../components/Shell';
import { Empty } from '../components/ui';
import type { Session } from '../types';
import { FormProblem, PasswordField } from './SignIn';

const EMPTY = { password1: '', password2: '' };

/** A superuser sets someone else's password. */
export function SetPassword({ session }: { session: Session }) {
  const { id = '' } = useParams();
  const { data: user, error: missing } = useRecordQuery({ name: 'user', id, search: '' });
  const [values, setValues] = useState(EMPTY);
  const [save, { isLoading, isSuccess, error, reset }] = useRunActionMutation();
  const errors = error ? saveErrors(error) : {};
  const field = (name: keyof typeof EMPTY, label: string) => (
    <PasswordField
      name={name} label={label} autoComplete="new-password" errors={errors} value={values[name]}
      onChange={(event) => { setValues({ ...values, [name]: event.target.value }); if (isSuccess) reset(); }}
    />
  );
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (isLoading) return;
    const body = new FormData();
    Object.entries(values).forEach(([name, value]) => body.append(name, value));
    if ((await save({ name: 'user', path: `${id}/password/`, body })).data) setValues(EMPTY);
  };
  return (
    <Shell session={session}>
      {missing && !user && <Empty href="/staff/user/" action="Back to the list">{problem(missing)}</Empty>}
      {!missing && !user && <p className="loading" role="status">Loading</p>}
      {user && (
        <>
          <div className="page-head"><div>
            <p><Go className="back" href={`/staff/user/${id}`}><Icon name="arrow-left" size={16} />{user.name}</Go></p>
            <h1>Set a new password</h1>
            <p>Use at least 8 characters, not only numbers. Tell {user.name} the new password yourself, because no email is sent.</p>
          </div></div>
          <form className="narrow-form" onSubmit={submit}>
            {field('password1', 'New password')}
            {field('password2', 'New password again')}
            <FormProblem errors={errors} />
            <button type="submit" className="button solid" disabled={isLoading}>{isLoading ? 'Saving' : 'Set password'}</button>
            {isSuccess && <p className="form-done" role="status">The password for {user.name} is changed.</p>}
          </form>
        </>
      )}
    </Shell>
  );
}
