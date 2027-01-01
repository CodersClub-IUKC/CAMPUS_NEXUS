import { useEffect } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { dismiss, type State } from '../api';

function Note({ id, kind, text }: State['notices'][number]) {
  const dispatch = useDispatch();
  useEffect(() => {
    // Problems stay until they are read.
    if (kind === 'error') return;
    const timer = setTimeout(() => dispatch(dismiss(id)), 7000);
    return () => clearTimeout(timer);
  }, [dispatch, id, kind]);
  return (
    <li className={kind}>
      <span>{text}</span>
      <button type="button" aria-label="Dismiss" onClick={() => dispatch(dismiss(id))}>×</button>
    </li>
  );
}

export function Notices() {
  const notices = useSelector((state: State) => state.notices);
  return <ul className="toasts" role="status" aria-live="polite">{notices.map((notice) => <Note key={notice.id} {...notice} />)}</ul>;
}
