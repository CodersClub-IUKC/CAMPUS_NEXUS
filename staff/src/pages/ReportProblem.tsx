import { TextField } from '@mui/material';
import { useState, type FormEvent } from 'react';
import { saveErrors, useReportProblemMutation } from '../api';
import { Shell } from '../components/Shell';
import type { Session } from '../types';

export function ReportProblem({ session }: { session: Session }) {
  const [subject, setSubject] = useState('');
  const [message, setMessage] = useState('');
  const [send, { isLoading, isSuccess, error, reset }] = useReportProblemMutation();
  const errors = error ? saveErrors(error) : {};
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = new FormData();
    body.append('subject', subject);
    body.append('message', message);
    const result = await send(body);
    if (!result.error) { setSubject(''); setMessage(''); }
  };
  return (
    <Shell session={session}>
      <div className="page-head"><div><h1>Report a problem</h1><p>Tell the people who run Campus Nexus what went wrong, or what would make it better.</p></div></div>
      <form className="narrow-form" onSubmit={submit}>
        <TextField label="What is it about?" required fullWidth value={subject} onChange={(event) => { setSubject(event.target.value); if (isSuccess) reset(); }} error={Boolean(errors.subject)} helperText={errors.subject?.[0]} slotProps={{ htmlInput: { maxLength: 200 } }} />
        <TextField label="What happened?" required fullWidth multiline minRows={6} value={message} onChange={(event) => setMessage(event.target.value)} error={Boolean(errors.message)} helperText={errors.message?.[0]} />
        {errors['']?.map((text) => <p key={text} className="form-error" role="alert">{text}</p>)}
        <button type="submit" className="button solid" disabled={isLoading}>{isLoading ? 'Sending' : 'Send'}</button>
        {isSuccess && <p className="form-done" role="status">Thank you. Your message was sent.</p>}
      </form>
    </Shell>
  );
}
