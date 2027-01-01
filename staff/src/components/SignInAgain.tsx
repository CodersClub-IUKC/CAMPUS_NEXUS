import { Dialog } from '@mui/material';
import { useDispatch, useSelector } from 'react-redux';
import { setSignedOut, signedInAgain, type State } from '../api';
import { SignInForm } from '../pages/SignIn';
import type { Session } from '../types';

/** Laid over the page when a sign-in ends mid-work. Whatever was being saved then finishes. */
export function SignInAgain({ session }: { session: Session }) {
  const open = useSelector((state: State) => state.signedOut);
  const dispatch = useDispatch();
  const done = (id: number) => {
    // Someone else's sign-in must not finish this person's work.
    if (id !== session.user.id) { window.location.assign('/staff/'); return; }
    dispatch(setSignedOut(false));
    signedInAgain();
  };
  return (
    <Dialog open={open} fullWidth maxWidth="xs" aria-labelledby="again">
      <div className="again"><h2 id="again">Sign in again</h2><p>You were signed out. Sign in to carry on where you left off.</p><SignInForm onDone={done} /></div>
    </Dialog>
  );
}
