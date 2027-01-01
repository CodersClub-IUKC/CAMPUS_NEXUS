import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { makeStore } from '../api';
import { App } from '../App';

const session = {
  user: { id: 5, name: 'New Person', first_name: 'New' }, role: 'dean', role_label: 'Dean', association: null,
  theme: { frame: '#070b3a', accent: '#1b55e2', 'accent-strong': '#1443b8' }, navigation: [], links: {}, can_add: {}, classic_admin: null,
};
let calls: string[];
let signedIn: boolean;
function serve(signInAs: [number, unknown] = [200, { id: 5 }]) {
  calls = [];
  vi.stubGlobal('fetch', vi.fn(async (input: Request) => {
    const path = new URL(input.url).pathname.replace('/api/staff/v1', '');
    calls.push(`${input.method} ${path}`);
    const answer = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    if (path === '/sign-in/') { signedIn = signInAs[0] === 200; return answer(...signInAs); }
    if (!signedIn) return answer(401, {});
    return answer(200, path === '/session/' ? session : path === '/attention/' ? { items: [] } : { messages: [] });
  }));
}
const open = (at: string) =>
  render(<Provider store={makeStore()}><RouterProvider router={createMemoryRouter([{ path: '*', element: <App /> }], { initialEntries: [at] })} /></Provider>);
const fillIn = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.type(await screen.findByLabelText(/^Username/), 'new');
  await user.type(screen.getByLabelText(/^Password/), 'secret');
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
};
beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()));
afterEach(() => { cleanup(); document.body.removeAttribute('style'); vi.unstubAllGlobals(); });

test('signed out, any address shows the sign-in page and why a try was refused', async () => {
  signedIn = false;
  serve([429, { errors: { '': ['Too many tries. Wait 60 seconds, then try again.'] }, wait: 60 }]);
  open('/payment/');
  await fillIn(userEvent.setup());
  expect(await screen.findByText(/Too many tries/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled();
});

test('a sign-in that ends mid-work holds the save, then finishes it once', async () => {
  signedIn = true;
  serve();
  open('/report-a-problem');
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/What is it about/), 'Slow list');
  await user.type(screen.getByLabelText(/What happened/), 'It took long');
  signedIn = false;
  await user.click(screen.getByRole('button', { name: 'Send' }));
  expect(await screen.findByText('Sign in again')).toBeInTheDocument();
  expect(screen.getByLabelText(/What happened/)).toHaveValue('It took long');
  await fillIn(user);
  expect(await screen.findByText(/Your message was sent/)).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByText('Sign in again')).toBeNull());
  expect(calls.filter((call) => call === 'POST /problem/')).toHaveLength(2); // Refused once, then accepted.
});
