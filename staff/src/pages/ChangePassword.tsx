import { useState } from 'react';
import { saveErrors, useChangePasswordMutation } from '../api';
import { Shell } from '../components/Shell';
import type { Session } from '../types';
import { FormProblem, PasswordField } from './SignIn';

const EMPTY = { old_password: '', new_password1: '', new_password2: '' };

export function ChangePassword({ session }: { session: Session }) {
  const [values, setValues] = useState(EMPTY);
  const [save, { isLoading, isSuccess, error, reset }] = useChangePasswordMutation();
  const errors = error ? saveErrors(error) : {};
  const field = (name: keyof typeof EMPTY, label: string, autoComplete: string) => (
    <PasswordField
      name={name} label={label} autoComplete={autoComplete} errors={errors} value={values[name]}
      onChange={(event) => { setValues({ ...values, [name]: event.target.value }); if (isSuccess) reset(); }}
    />
  );
  return (
    <Shell session={session}>
      <div className="page-head"><div><h1>Change password</h1><p>Use at least 8 characters, not only numbers.</p></div></div>
      <form className="narrow-form" onSubmit={async (event) => { event.preventDefault(); if (!(await save(values)).error) setValues(EMPTY); }}>
        {field('old_password', 'Current password', 'current-password')}
        {field('new_password1', 'New password', 'new-password')}
        {field('new_password2', 'New password again', 'new-password')}
        <FormProblem errors={errors} />
        <button type="submit" className="button solid" disabled={isLoading}>{isLoading ? 'Saving' : 'Change password'}</button>
        {isSuccess && <p className="form-done" role="status">Your password is changed.</p>}
      </form>
    </Shell>
  );
}
