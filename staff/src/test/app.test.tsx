import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import dayjs from 'dayjs';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { makeStore } from '../api';
import { App } from '../App';
import { kindOf } from '../components/art';
import { placeBubbles, ringOrder } from '../components/charts';
import { countdown, due, plainAmount, short } from '../format';
import type { AssociationRow } from '../types';
import { PaymentForm } from '../pages/AssociationAdmin';

const row = (id: number, members: number, rate: number | null = 80): AssociationRow => ({ id, name: `A${id}`, members, billed: 1, owed: 0, rate });

function serve(routes: Record<string, [number, unknown]>) {
  const calls: Request[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: Request) => {
    calls.push(input.clone());
    const path = new URL(input.url).pathname.replace('/api/staff/v1', '');
    const [status, body] = routes[`${input.method} ${path}`] ?? [404, {}];
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  }));
  return calls;
}
const session = {
  user: { id: 5, name: 'New Person', first_name: 'New' }, role: null, role_label: 'Staff', association: null,
  theme: { frame: '#070b3a', accent: '#1b55e2', 'accent-strong': '#1443b8' }, navigation: [], links: {}, can_add: {},
  classic_admin: null,
};
const show = (ui: React.ReactNode, at = '/') =>
  render(<Provider store={makeStore()}><RouterProvider router={createMemoryRouter([{ path: '*', element: ui }], { initialEntries: [at] })} /></Provider>);
afterEach(() => vi.unstubAllGlobals());

describe('words and numbers', () => {
  const now = dayjs('2027-01-15T23:30');
  test('short money', () => {
    expect([0, 9500, 12_000, 846_000, 999_600, 8_400_000, -2_000_000].map(short)).toEqual(['0', '9,500', '12K', '846K', '1M', '8.4M', '-2M']);
  });
  test('due dates count calendar days, not hours', () => {
    expect(due('2027-01-14', now)).toEqual({ text: '1 day late', late: true });
    expect(due('2027-01-16', now).text).toBe('Tomorrow');
    expect(due(null, now).late).toBe(false);
    expect(countdown('2027-01-25T09:00', now)).toBe('in 10 days');
  });
  test('typed amounts lose their separators', () => expect(plainAmount('12, 000')).toBe('12000'));
  test('artwork follows the event title', () => {
    expect(['Guild elections open', 'Hack night', 'Annual iftar', 'Freshers meet'].map(kindOf)).toEqual(['vote', 'hack', 'faith', 'guild']);
  });
});

describe('charts', () => {
  test('the ring keeps every association once, whatever the count', () => {
    for (const count of [1, 2, 5, 6, 24, 61]) {
      const rows = Array.from({ length: count }, (_, i) => row(i, count - i));
      expect(new Set(ringOrder(rows).map((r) => r.id)).size).toBe(count);
    }
  });
  test('circles never overlap', () => {
    const placed = placeBubbles(Array.from({ length: 40 }, (_, i) => row(i, 40 - i, 80 + (i % 5))), (rate) => rate * 10);
    for (const a of placed) for (const b of placed) if (a !== b) expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(a.r + b.r);
  });
});

describe('the app', () => {
  test('explains an account with no role', async () => {
    serve({ 'GET /session/': [200, session], 'GET /dashboard/': [200, { role: null, data: null }] });
    show(<App />);
    expect(await screen.findByText('Your account has no role yet')).toBeInTheDocument();
  });
  test('offers a retry when the server fails', async () => {
    serve({ 'GET /session/': [500, {}] });
    show(<App />);
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

describe('event posters', () => {
  test('the uploaded picture takes the place of the artwork, unless it fails to load', async () => {
    const event = (id: number, title: string, poster: string | null) => ({ id, title, poster, date: '2099-01-05T09:00:00Z', venue: 'A13', association: 'Law', registered: 0, url: `/staff/event/${id}` });
    const data = { events: [event(1, 'Fest', '/media/a.jpg'), event(2, 'Business', null)], draft_count: 0, announcement_count: 0, announcements: [], cabinet: null, executives: [], members: 1, associations: 1 };
    serve({ 'GET /session/': [200, { ...session, role: 'guild' }], 'GET /dashboard/': [200, { role: 'guild', data }], 'GET /attention/': [200, { items: [] }] });
    show(<App />);
    const poster = await screen.findByRole('img', { name: 'Poster for Fest' });
    expect(poster).toHaveAttribute('src', '/media/a.jpg');
    expect(document.querySelectorAll('.poster svg')).toHaveLength(1);
    fireEvent.error(poster);
    expect(screen.queryByRole('img', { name: 'Poster for Fest' })).toBeNull();
    expect(document.querySelector('.billboard-art svg')).toBeTruthy();
  });
});

describe('recording a payment', () => {
  const charge = { id: 7, member: 'Aisha Kato', registration_number: '21', association: 'Law', title: 'Annual membership', due_date: null, left: 30000 };
  test('fills in the balance, blocks overpayment and shows what the server refuses', async () => {
    const calls = serve({
      'GET /open-charges/': [200, { results: [charge] }],
      'POST /payments/': [400, { errors: { charge: ['Choose a charge that is still open.'] } }],
    });
    const user = userEvent.setup();
    show(<PaymentForm picked={charge} onPick={() => {}} />);
    const amount = screen.getByLabelText(/Cash received/);
    await waitFor(() => expect(amount).toHaveValue('30,000'));
    await user.clear(amount);
    await user.type(amount, '30,001');
    expect(screen.getByRole('button', { name: 'Save payment' })).toBeDisabled();
    await user.clear(amount);
    await user.type(amount, '12,000');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByText('Choose a charge that is still open.')).toBeInTheDocument();
    const post = calls.find((call) => call.method === 'POST');
    expect(await post?.json()).toEqual({ charge: 7, amount: '12000' });
  });
});
