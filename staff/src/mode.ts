import { useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';

export type Mode = 'light' | 'dark';

/** The same name is read by the small script in templates/staff/app.html, which sets the mode before the page is drawn. */
const KEY = 'campus-nexus-mode';
const device = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const listeners = new Set<() => void>();

function saved(): Mode | null {
  try {
    const value = localStorage.getItem(KEY);
    return value === 'light' || value === 'dark' ? value : null;
  } catch { return null; } // Storage can be switched off.
}

const wanted = (): Mode => saved() ?? (device?.matches ? 'dark' : 'light');
let mode = wanted();
document.documentElement.dataset.mode = mode;

function show(next: Mode) {
  if (next === mode) return;
  mode = next;
  document.documentElement.dataset.mode = mode;
  listeners.forEach((listener) => listener());
}

// Follow the device until the person chooses, and follow a choice made in another tab.
device?.addEventListener?.('change', () => show(wanted()));
window.addEventListener('storage', (event) => { if (event.key === KEY || event.key === null) show(wanted()); });

// Paper is white, so print in light mode.
window.addEventListener('beforeprint', () => flushSync(() => show('light')));
window.addEventListener('afterprint', () => show(wanted()));

export function setMode(next: Mode) {
  try { localStorage.setItem(KEY, next); } catch { /* It still changes for this visit. */ }
  show(next);
}

const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };
export const useMode = () => useSyncExternalStore(subscribe, () => mode);
