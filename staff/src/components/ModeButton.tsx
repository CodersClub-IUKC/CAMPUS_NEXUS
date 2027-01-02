import { setMode, useMode } from '../mode';
import { Icon } from './Icon';

export function ModeButton() {
  const next = useMode() === 'dark' ? 'light' : 'dark';
  const label = `Switch to ${next} mode`;
  return <button type="button" className="mode" aria-label={label} title={label} onClick={() => setMode(next)}><Icon name={next === 'dark' ? 'moon' : 'sun'} /></button>;
}
