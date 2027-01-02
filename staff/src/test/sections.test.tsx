import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { makeStore } from '../api';
import { App } from '../App';
import { blankRow, formBody, isShown, startingRows, startingValues } from '../forms';
import type { Field, Inline, RecordPage } from '../types';

const field = (name: string, value: Field['value'] = '', more: Partial<Field> = {}): Field => ({ name, label: name, kind: 'text', value, ...more });
const section = { name: 'event', title: 'Events', one: 'event', can_add: true };
const inline: Inline = {
  prefix: 'fees', title: 'Fees', one: 'fee', section: 'fee', initial: 1, max: null, can_add: true, can_delete: true,
  rows: [{ id: 7, name: 'Old fee', fields: [field('fees-0-amount', '500.00', { kind: 'number' })], hidden: [{ name: 'fees-0-id', value: '7' }] }],
  template: { fields: [field('fees-__prefix__-amount', '', { kind: 'number' })], hidden: [{ name: 'fees-__prefix__-id', value: '' }] },
};
const page = (fields: Field[], inlines: Inline[] = []): RecordPage => ({
  section, id: 3, name: 'Moot court', picture: null, groups: [{ title: '', description: '', fields }], inlines,
  can_save: true, can_delete: true, tools: [], facts: [], password_url: null,
});

describe('what a form sends', () => {
  test('moments go as UTC, unticked boxes are left out and amounts lose their commas', () => {
    const made = page([field('when', '2027-02-01T08:00:00Z', { kind: 'datetime' }), field('open', false, { kind: 'bool' }), field('amount', '', { kind: 'number' })]);
    const { body } = formBody(made, { ...startingValues(made), amount: '45,000' }, {});
    expect(Object.fromEntries(body)).toEqual({ when_0: '2027-02-01', when_1: '08:00:00', amount: '45000' });
  });
  test('rows that are added and removed are numbered the way Django expects', () => {
    const made = page([], [inline]);
    const rows = startingRows(made);
    const added = blankRow(inline, 'new0');
    rows.fees = [{ ...rows.fees[0], removed: true }, added.row];
    const { body, sentAs } = formBody(made, { ...startingValues(made), ...added.values, 'fees-new0-amount': '900' }, rows);
    expect(Object.fromEntries(body)).toEqual({
      'fees-TOTAL_FORMS': '2', 'fees-INITIAL_FORMS': '1', 'fees-0-id': '7', 'fees-0-amount': '500', 'fees-0-DELETE': 'on', 'fees-1-id': '', 'fees-1-amount': '900',
    });
    expect(sentAs['fees-1-amount']).toBe('fees-new0-amount');
  });
  test('details that do not apply are hidden', () => {
    expect(isShown('fee', 'grace_days', { fee_type: 'membership' })).toBe(false);
    expect(isShown('payment', 'purpose', { fee: '4' })).toBe(false);
    expect(isShown('announcement', 'faculty', { audience: 'faculty' })).toBe(true);
  });
});

const session = {
  user: { id: 5, name: 'New Person', first_name: 'New' }, role: 'superuser', role_label: 'Superuser', association: null,
  theme: { frame: '#070b3a', accent: '#1b55e2', 'accent-strong': '#1443b8' }, navigation: [], links: {}, can_add: {},
  classic_admin: null,
};
let posts: { path: string; body: FormData }[];
function serve(routes: Record<string, unknown>) {
  posts = [];
  vi.stubGlobal('fetch', vi.fn(async (input: Request) => {
    const path = new URL(input.url).pathname.replace('/api/staff/v1', '');
    if (input.method === 'POST') posts.push({ path, body: new FormData() });
    const body = { '/session/': session, '/attention/': { items: [] }, ...routes }[path];
    return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404, headers: { 'Content-Type': 'application/json' } });
  }));
}
const open = (at: string) =>
  render(<Provider store={makeStore()}><RouterProvider router={createMemoryRouter([{ path: '*', element: <App /> }], { initialEntries: [at] })} /></Provider>);
beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()));
afterEach(() => { cleanup(); document.body.removeAttribute('style'); vi.unstubAllGlobals(); });

const list = {
  section, columns: [{ name: 'title', label: 'Title', sort: 1 }], rows: [{ id: 3, name: 'Moot court', cells: [{ type: 'text', value: 'Moot court' }] }],
  count: 1, total: 1, page: 1, pages: 1, searchable: true, filtered: false, filters: [], ordering: {},
  actions: [{ name: 'delete_selected', label: 'Delete', confirm: '', page: null, danger: true, reason: '' }],
};

describe('pages', () => {
  test('a bulk action asks first and does nothing when refused', async () => {
    serve({ '/sections/event/': list, '/sections/event/action/': { messages: [{ kind: 'success', text: 'Done' }] } });
    open('/event');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('checkbox', { name: 'Choose Moot court' }));
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Keep as it is' }));
    expect(posts).toHaveLength(0);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete' }));
    expect(await screen.findByText('Done')).toBeInTheDocument();
    expect(posts.map((post) => post.path)).toEqual(['/sections/event/action/']);
  });
  test('leaving a changed form asks first', async () => {
    serve({ '/sections/event/3/': page([field('title', 'Moot court')]), '/sections/event/': list });
    open('/event/3');
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('title'), ' final');
    await user.click(screen.getByRole('link', { name: 'Events' }));
    expect(await screen.findByText('Leave without saving?')).toBeInTheDocument();
  });
  const blank = { ...page([field('Title')]), id: null, name: 'New event', can_delete: false };
  test('a saved new record leaves an empty form and a way to open it', async () => {
    serve({ '/sections/event/new/': blank });
    const normal = fetch;
    vi.stubGlobal('fetch', vi.fn(async (input: Request) => (input.method === 'POST'
      ? new Response(JSON.stringify({ id: 9, name: 'Chess night', messages: [] }), { status: 201, headers: { 'Content-Type': 'application/json' } })
      : normal(input))));
    open('/event/new');
    await userEvent.type(await screen.findByLabelText('Title'), 'Chess night');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Chess night is added/)).toBeTruthy();
    await waitFor(() => expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe(''));
    expect(screen.getByRole('link', { name: 'Open it' }).getAttribute('href')).toContain('/event/9');
  });
  test('a chosen poster is shown before it is saved', async () => {
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:poster', revokeObjectURL: () => {} }));
    serve({ '/sections/event/new/': { ...blank, groups: [{ title: '', description: '', fields: [field('poster', '', { kind: 'image' })] }] } });
    open('/event/new');
    await userEvent.upload(await screen.findByLabelText('Choose a file'), new File(['x'], 'iftar.png', { type: 'image/png' }));
    expect(await screen.findByRole('img', { name: 'Chosen picture: iftar.png' })).toHaveAttribute('src', 'blob:poster');
  });
  test('a ring turns while a page is on its way, and goes when it arrives', async () => {
    serve({});
    const normal = fetch;
    let arrive = () => {};
    vi.stubGlobal('fetch', vi.fn(async (input: Request) => {
      if (input.url.includes('/sections/event/')) {
        await new Promise<void>((go) => { arrive = go; });
        return new Response(JSON.stringify(list), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return normal(input);
    }));
    open('/event');
    await waitFor(() => expect(document.querySelector('.loading-ring i')).toBeTruthy());
    arrive();
    await waitFor(() => expect(document.querySelector('.loading-ring i')).toBeNull());
  });
  test('an address copied from the classic admin opens the same list here', async () => {
    serve({ '/sections/event/': list });
    open('/campus_nexus/event/#permissions-tab');
    expect(await screen.findByRole('heading', { level: 1 })).toBeTruthy();
    expect(vi.mocked(fetch).mock.calls.some(([input]) => new URL((input as Request).url).pathname.endsWith('/sections/event/'))).toBe(true);
  });
  test('the search box lists what it finds', async () => {
    serve({
      '/sections/event/': list,
      '/search/': { query: 'hal', groups: [{ label: 'Members', icon: 'users', items: [{ text: 'Halima Tester', url: '/staff/member/9' }], has_more: false, list_url: '/staff/member/' }] },
    });
    open('/event');
    await userEvent.setup().type(await screen.findByRole('combobox', { name: 'Search' }), 'hal');
    expect(await screen.findByRole('option', { name: 'Halima Tester' })).toBeInTheDocument();
  });
});
