import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';

const KEY = 'campus-nexus-mode';
let deviceChanged: () => void;

/** Loads the button afresh, as opening the page does. */
async function open(deviceIsDark: boolean) {
  vi.resetModules();
  const device = { matches: deviceIsDark, addEventListener: (_name: string, listener: () => void) => { deviceChanged = listener; } };
  vi.stubGlobal('matchMedia', () => device);
  const { ModeButton } = await import('../components/ModeButton');
  render(<ModeButton />);
  return device;
}
const shown = () => document.documentElement.dataset.mode;
beforeEach(() => localStorage.clear());

test('follows the device until the person chooses, then keeps their choice', async () => {
  const device = await open(true);
  expect(shown()).toBe('dark');
  device.matches = false;
  act(() => deviceChanged());
  expect(shown()).toBe('light');
  await userEvent.click(screen.getByRole('button', { name: 'Switch to dark mode' }));
  expect([shown(), localStorage.getItem(KEY)]).toEqual(['dark', 'dark']);
  act(() => deviceChanged());
  expect(shown()).toBe('dark');
  expect(screen.getByRole('button', { name: 'Switch to light mode' })).toBeInTheDocument();
});

test('a saved choice wins over the device', async () => {
  localStorage.setItem(KEY, 'light');
  await open(true);
  expect(shown()).toBe('light');
});
