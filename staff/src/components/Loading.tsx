import { useEffect, useState, type AnchorHTMLAttributes, type MouseEvent } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { fetching, notify, type State } from '../api';

/** Checked quietly or shown inside their own box, so they don't need the ring. */
const QUIET = ['attention', 'search', 'openCharges', 'choices'];

/** Whether something the person is waiting for is on its way. */
export function isWaiting(state: State): boolean {
  if (state.fetching > 0) return true;
  const { queries, mutations } = state.staffApi;
  const sent = Object.values(mutations).filter((one) => one?.status === 'pending');
  // While signed out, other requests are held until the person is back.
  if (state.signedOut) return sent.some((one) => one?.endpointName === 'signIn');
  return sent.length > 0 || Object.values(queries).some((one) => one?.status === 'pending' && !QUIET.includes(one.endpointName ?? '')
    // The dashboard and menu also refresh by themselves, with the old copy still on show.
    && !(['dashboard', 'session'].includes(one.endpointName ?? '') && one.data !== undefined));
}

/** The turning ring. Quick answers never show it, and once shown it stays long enough to be seen. */
export function LoadingRing() {
  const waiting = useSelector(isWaiting);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setShown(waiting), waiting ? 100 : 350);
    return () => clearTimeout(timer);
  }, [waiting]);
  return <div className="loading-ring" role="status">{shown && <><i aria-hidden="true" /><span className="hidden">Loading</span></>}</div>;
}

/** A file to save. It is fetched here, so the ring can show until it is ready. */
export function Download({ href, children, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  const dispatch = useDispatch();
  const save = async (event: MouseEvent) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    dispatch(fetching(1));
    try {
      const answer = await fetch(href, { credentials: 'same-origin' });
      if (!answer.ok) throw new Error(String(answer.status));
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await answer.blob());
      link.download = answer.headers.get('Content-Disposition')?.match(/filename="?([^";]+)/)?.[1] ?? 'campus-nexus';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
    } catch {
      dispatch(notify([{ kind: 'error', text: "That file didn't download. Check your connection and try again." }]));
    } finally {
      dispatch(fetching(-1));
    }
  };
  return <a href={href} onClick={save} {...rest}>{children}</a>;
}
