import { Dialog, TextField } from '@mui/material';
import { useId, useState, type ReactNode } from 'react';

export interface Question { title: string; body?: ReactNode; confirm: string; danger?: boolean; reason?: string; blocked?: boolean }

/** Asks before anything that can't be taken back, or that emails people. */
export function Confirm({ question, busy, onCancel, onConfirm }: {
  question: Question; busy?: boolean; onCancel: () => void; onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState('');
  const title = useId();
  return (
    <Dialog open onClose={onCancel} aria-labelledby={title} slotProps={{ paper: { className: 'dialog' } }}>
      <h2 id={title}>{question.title}</h2>
      {question.body && <div>{question.body}</div>}
      {question.reason && (
        <TextField label={question.reason} multiline minRows={2} fullWidth value={reason} onChange={(event) => setReason(event.target.value)} />
      )}
      <div className="buttons">
        {!question.blocked && (
          <button type="button" className={question.danger ? 'button danger' : 'button solid'} disabled={busy} onClick={() => onConfirm(reason.trim())}>
            {busy ? 'Working' : question.confirm}
          </button>
        )}
        <button type="button" className="button quiet" onClick={onCancel}>{question.blocked ? 'Close' : 'Keep as it is'}</button>
      </div>
    </Dialog>
  );
}
