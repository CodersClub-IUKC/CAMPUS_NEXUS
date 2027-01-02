import { TextField, type TextFieldProps } from '@mui/material';
import { ThemeProvider } from '@mui/material/styles';
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { saveErrors, useForgotPasswordMutation, useResetLinkQuery, useResetPasswordMutation, useSignInMutation } from '../api';
import mark from '../assets/nexus-mark.png';
import { ModeButton } from '../components/ModeButton';
import { useMode } from '../mode';
import { buildTheme, CAMPUS } from '../theme';
import type { FieldErrors } from '../types';

function Door({ title, lead, children }: { title: string; lead?: ReactNode; children: ReactNode }) {
  const mode = useMode();
  const theme = useMemo(() => buildTheme(CAMPUS, mode), [mode]);
  return (
    <ThemeProvider theme={theme}>
      <div className="door">
        <div className="door-brand"><img src={mark} alt="" /><p>Campus Nexus<small>Staff workspace</small></p></div>
        <main className="sheet"><ModeButton /><div className="door-body"><h1>{title}</h1>{lead && <p className="door-lead">{lead}</p>}{children}</div></main>
      </div>
    </ThemeProvider>
  );
}

export function PasswordField({ errors, name, ...rest }: { errors: FieldErrors; name: string } & TextFieldProps) {
  const [shown, setShown] = useState(false);
  return (
    <div className="password">
      <TextField
        {...rest} name={name} type={shown ? 'text' : 'password'} required fullWidth
        error={Boolean(errors[name])} helperText={errors[name]?.join(' ')}
      />
      <button type="button" aria-pressed={shown} aria-label={`Show ${String(rest.label).toLowerCase()}`} onClick={() => setShown(!shown)}>{shown ? 'Hide' : 'Show'}</button>
    </div>
  );
}

export const FormProblem = ({ errors }: { errors: FieldErrors }) =>
  errors['']?.map((text) => <p key={text} className="form-error" role="alert">{text}</p>);

const values = (event: FormEvent<HTMLFormElement>) => Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;

export function SignInForm({ username, onDone }: { username?: string; onDone: (id: number) => void }) {
  const [signIn, { isLoading, error }] = useSignInMutation();
  const errors = error ? saveErrors(error) : {};
  const wait = (error as { data?: { wait?: number } } | undefined)?.data?.wait ?? 0;
  const [blocked, setBlocked] = useState(false);
  useEffect(() => {
    if (!wait) return;
    setBlocked(true);
    const timer = setTimeout(() => setBlocked(false), wait * 1000);
    return () => clearTimeout(timer);
  }, [error, wait]);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const { username: name, password } = values(event);
    const result = await signIn({ username: name, password });
    if (result.data) onDone(result.data.id);
  };
  return (
    <form className="door-form" onSubmit={submit}>
      <TextField label="Username" name="username" required fullWidth autoFocus={!username} defaultValue={username} autoComplete="username" slotProps={{ htmlInput: { autoCapitalize: 'none', spellCheck: false } }} error={Boolean(errors.username)} helperText={errors.username?.[0]} />
      <PasswordField label="Password" name="password" errors={errors} autoFocus={Boolean(username)} autoComplete="current-password" />
      {(!wait || blocked) && <FormProblem errors={errors} />}
      <button type="submit" className="button solid" disabled={isLoading || blocked}>{isLoading ? 'Signing in' : 'Sign in'}</button>
    </form>
  );
}

/** Shown at whatever address was opened, so signing in lands on that page. */
export function SignIn({ wrongAccount }: { wrongAccount: boolean }) {
  const [params] = useSearchParams();
  const next = params.get('next') ?? '';
  const done = () => (next.startsWith('/admin/') ? window.location.assign(next) : window.location.reload());
  return (
    <Door title="Sign in" lead={wrongAccount ? "You're signed in with an account that isn't for staff. Use your staff account." : 'Use your staff account.'}>
      <SignInForm onDone={done} />
      <p><Link className="door-link" to="/forgot-password">Forgot your password or username?</Link></p>
    </Door>
  );
}

export function ForgotPassword() {
  const [send, { isLoading, isSuccess, error }] = useForgotPasswordMutation();
  const errors = error ? saveErrors(error) : {};
  const back = <p><Link className="door-link" to="/">Back to sign in</Link></p>;
  if (isSuccess) {
    return <Door title="Check your email" lead="If that address belongs to a staff account, we've sent it your username and a link to set a new password. It can take a few minutes, and may land in spam.">{back}</Door>;
  }
  return (
    <Door title="Forgot your password?" lead="Enter your staff email address. We'll send your username and a link to set a new password.">
      <form className="door-form" onSubmit={(event) => { event.preventDefault(); void send(values(event).email); }}>
        <TextField label="Email" name="email" type="email" required fullWidth autoFocus autoComplete="email" error={Boolean(errors.email)} helperText={errors.email?.[0]} />
        <FormProblem errors={errors} />
        <button type="submit" className="button solid" disabled={isLoading}>{isLoading ? 'Sending' : 'Send the link'}</button>
      </form>
      {back}
    </Door>
  );
}

export function ResetPassword() {
  const { uid, token } = useParams();
  const link = `${uid}/${token}`;
  const { data, error: linkError, isLoading: checking, refetch } = useResetLinkQuery(link);
  const [save, { data: saved, isLoading, error }] = useResetPasswordMutation();
  const errors = error ? saveErrors(error) : {};
  if (checking) return <Door title="Set a new password"><p role="status">Checking your link</p></Door>;
  if (saved) {
    return <Door title="Your password is set" lead="Use it the next time you sign in."><a className="button solid" href={saved.sign_in}>Go to sign in</a></Door>;
  }
  if (!data) {
    return (linkError as { status?: number } | undefined)?.status === 404
      ? <Door title="This link no longer works" lead="It has expired or was already used."><Link className="button solid" to="/forgot-password">Send me a new link</Link></Door>
      : <Door title="We couldn't check your link" lead="Check your connection, then try again."><button type="button" className="button solid" onClick={refetch}>Try again</button></Door>;
  }
  return (
    <Door title="Set a new password" lead={<>For <strong>{data.username}</strong>. Use at least 8 characters, not only numbers.</>}>
      <form className="door-form" onSubmit={(event) => { event.preventDefault(); const { new_password1, new_password2 } = values(event); void save({ link, new_password1, new_password2 }); }}>
        <input type="text" name="username" autoComplete="username" value={data.username} readOnly hidden />
        <PasswordField label="New password" name="new_password1" errors={errors} autoFocus autoComplete="new-password" />
        <PasswordField label="New password again" name="new_password2" errors={errors} autoComplete="new-password" />
        <FormProblem errors={errors} />
        <button type="submit" className="button solid" disabled={isLoading}>{isLoading ? 'Saving' : 'Save password'}</button>
      </form>
    </Door>
  );
}
