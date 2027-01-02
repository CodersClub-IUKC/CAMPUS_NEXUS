import { configureStore, createSlice, type PayloadAction } from '@reduxjs/toolkit';
import { createApi, fetchBaseQuery, type BaseQueryFn, type FetchArgs, type FetchBaseQueryError } from '@reduxjs/toolkit/query/react';
import type {
  Attention, BillingReport, Choice, Dashboard, EventRow, FieldErrors, ImportCheck, ImportModule, Notice, OpenCharge, Permissions, RecordPage, SearchGroup, SectionList, Session,
} from './types';

/** Django's CSRF cookie, which changes at every sign-in, so read it each time. */
export function csrfToken() {
  return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? '';
}

const query = fetchBaseQuery({
  baseUrl: `${window.location.origin}/api/staff/v1/`,
  credentials: 'same-origin',
  prepareHeaders: (headers) => {
    headers.set('X-CSRFToken', csrfToken());
    return headers;
  },
});

let waiting: (() => void)[] = [];

/** Runs again everything that was held while the person was signed out. */
export function signedInAgain() {
  const held = waiting;
  waiting = [];
  held.forEach((go) => go());
}

/** A sign-in that ends mid-work holds each request until the person is back, so nothing they typed is lost. */
const signedInQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = async (args, api, extra) => {
  const result = await query(args, api, extra);
  const working = Boolean(staffApi.endpoints.session.select()(api.getState() as never).data);
  const own = ['signIn', 'signOut'].includes(api.endpoint);
  if (result.error?.status !== 401 || !working || own) return result;
  api.dispatch(setSignedOut(true));
  await new Promise<void>((go) => { waiting.push(go); });
  return query(args, api, extra);
};

const form = (values: Record<string, string>) => {
  const body = new FormData();
  Object.entries(values).forEach(([name, value]) => body.append(name, value));
  return body;
};

export const staffApi = createApi({
  reducerPath: 'staffApi',
  baseQuery: signedInQuery,
  tagTypes: ['Dashboard', 'Session', 'Section'],
  endpoints: (build) => ({
    session: build.query<Session, void>({ query: () => 'session/', providesTags: ['Session'] }),
    signIn: build.mutation<{ id: number }, { username: string; password: string }>({
      query: (values) => ({ url: 'sign-in/', method: 'POST', body: form(values) }),
    }),
    signOut: build.mutation<unknown, void>({ query: () => ({ url: 'sign-out/', method: 'POST' }) }),
    changePassword: build.mutation<unknown, { old_password: string; new_password1: string; new_password2: string }>({
      query: (values) => ({ url: 'password/', method: 'POST', body: form(values) }),
    }),
    forgotPassword: build.mutation<unknown, string>({
      query: (email) => ({ url: 'password/forgot/', method: 'POST', body: form({ email }) }),
    }),
    resetLink: build.query<{ username: string }, string>({ query: (link) => `password/reset/${link}/` }),
    resetPassword: build.mutation<{ sign_in: string }, { link: string; new_password1: string; new_password2: string }>({
      query: ({ link, ...values }) => ({ url: `password/reset/${link}/`, method: 'POST', body: form(values) }),
    }),
    dashboard: build.query<Dashboard, void>({ query: () => 'dashboard/', providesTags: ['Dashboard'] }),
    search: build.query<{ query: string; groups: SearchGroup[] }, string>({
      query: (q) => ({ url: 'search/', params: { q } }),
    }),
    openCharges: build.query<{ results: OpenCharge[] }, string>({
      query: (q) => ({ url: 'open-charges/', params: { q } }),
      providesTags: ['Dashboard'],
    }),
    recordPayment: build.mutation<
      { reference: string; member: string; amount: number; balance: number },
      { charge: number; amount: string }
    >({
      query: (body) => ({ url: 'payments/', method: 'POST', body }),
      invalidatesTags: (result) => (result ? ['Dashboard', 'Section'] : []),
    }),
    audiences: build.query<{ faculties: { id: number; name: string }[]; associations: { id: number; name: string }[] }, void>({
      query: () => 'announcements/',
    }),
    draftAnnouncement: build.mutation<
      { id: number; title: string; url: string },
      { title: string; message: string; audience: string; faculty?: string; association?: string }
    >({
      query: (body) => ({ url: 'announcements/', method: 'POST', body }),
      invalidatesTags: (result) => (result ? ['Dashboard', 'Section'] : []),
    }),

    /* Every change can alter other lists, the dashboard and the menu's counts, so all are fetched again. */
    section: build.query<SectionList, { name: string; search: string }>({
      query: ({ name, search }) => `sections/${name}/${search}`,
      providesTags: ['Section'],
      keepUnusedDataFor: 30,
    }),
    record: build.query<RecordPage, { name: string; id: string; search?: string }>({
      query: ({ name, id, search = '' }) => `sections/${name}/${id}/${search}`,
      providesTags: ['Section'],
      keepUnusedDataFor: 0,
    }),
    choices: build.query<{ choices: Choice[] }, { name: string; id: string; field: string; q: string; within?: string }>({
      query: ({ name, id, field, q, within }) => ({
        url: `sections/${name}/choices/`, params: { field, q, ...(id !== 'new' && { id }), ...(within && { within }) },
      }),
    }),
    saveRecord: build.mutation<{ id: number; name: string; messages: Notice[] }, { name: string; id: string; body: FormData }>({
      query: ({ name, id, body }) => ({ url: `sections/${name}/${id}/`, method: 'POST', body }),
      invalidatesTags: (result) => (result ? ['Dashboard', 'Section', 'Session'] : []),
    }),
    /** `path` is action/, 12/delete/ or 12/tools/activate/. */
    runAction: build.mutation<{ messages: Notice[] }, { name: string; path: string; body: FormData }>({
      query: ({ name, path, body }) => ({ url: `sections/${name}/${path}`, method: 'POST', body }),
      invalidatesTags: ['Dashboard', 'Section', 'Session'],
    }),
    attention: build.query<Attention, void>({ query: () => 'attention/', providesTags: ['Section'] }),
    calendar: build.query<{ can_add: boolean; events: EventRow[] }, { from: string; to: string }>({
      query: (params) => ({ url: 'calendar/', params }), providesTags: ['Section'],
    }),
    billing: build.query<BillingReport, string>({
      query: (association) => ({ url: 'billing/', params: association ? { association } : {} }), providesTags: ['Section'],
    }),
    sendReminders: build.mutation<{ messages: Notice[] }, 'overdue' | 'due_soon'>({
      query: (scope) => { const body = new FormData(); body.append('scope', scope); return { url: 'reminders/', method: 'POST', body }; },
    }),
    reportProblem: build.mutation<unknown, FormData>({
      query: (body) => ({ url: 'problem/', method: 'POST', body }), invalidatesTags: ['Section'],
    }),
    modules: build.query<{ groups: { label: string; modules: ImportModule[] }[] }, void>({ query: () => 'imports/' }),
    checkImport: build.mutation<ImportCheck, { key: string; body: FormData }>({
      query: ({ key, body }) => ({ url: `imports/${key}/`, method: 'POST', body }),
    }),
    confirmImport: build.mutation<{ created: number; updated: number; skipped: number }, string>({
      query: (key) => ({ url: `imports/${key}/confirm/`, method: 'POST' }), invalidatesTags: ['Dashboard', 'Section', 'Session'],
    }),
    permissions: build.query<Permissions, void>({ query: () => 'permissions/' }),
    setPermission: build.mutation<Permissions, { role: string; section?: string; action?: string; on?: '0' | '1'; reset?: '1' }>({
      query: (change) => {
        const body = new FormData();
        Object.entries(change).forEach(([name, value]) => value !== undefined && body.append(name, value));
        return { url: 'permissions/', method: 'POST', body };
      },
      // The reply is the whole new state, so the page shows what the server kept.
      async onQueryStarted(_change, { dispatch, queryFulfilled }) {
        try {
          const { data } = await queryFulfilled;
          dispatch(staffApi.util.updateQueryData('permissions', undefined, () => data));
        } catch { /* The page says what went wrong. */ }
      },
      invalidatesTags: ['Dashboard', 'Section'],
    }),
    billMembers: build.query<{ bill: string; amount: number; members: { id: number; name: string; number: string }[] }, string>({
      query: (id) => `sections/bill/${id}/members/`,
      keepUnusedDataFor: 0,
    }),
    deletion: build.query<{ also: { label: string; count: number }[]; blocked: boolean; why: string }, { name: string; id: string }>({
      query: ({ name, id }) => `sections/${name}/${id}/delete/`,
      keepUnusedDataFor: 0,
    }),
  }),
});

const signedOut = createSlice({
  name: 'signedOut', initialState: false, reducers: { setSignedOut: (_state, { payload }: PayloadAction<boolean>) => payload },
});
export const { setSignedOut } = signedOut.actions;

/** How many files are being fetched for the person. */
const files = createSlice({
  name: 'fetching', initialState: 0, reducers: { fetching: (state, { payload }: PayloadAction<number>) => state + payload },
});
export const { fetching } = files.actions;

const notices = createSlice({
  name: 'notices',
  initialState: [] as (Notice & { id: number })[],
  reducers: {
    notify: (state, { payload }: PayloadAction<Notice[]>) => {
      const from = (state[state.length - 1]?.id ?? 0) + 1;
      state.push(...payload.map((notice, i) => ({ ...notice, id: from + i })));
    },
    dismiss: (state, { payload }: PayloadAction<number>) => state.filter((notice) => notice.id !== payload),
  },
});
export const { notify, dismiss } = notices.actions;

/** What the server said went wrong, for anything that isn't a form. */
export const problem = (error: unknown) => {
  const { data, status, originalStatus } = (error ?? {}) as { data?: { detail?: string }; status?: unknown; originalStatus?: number };
  return data?.detail ?? (status === 404 || originalStatus === 404
    ? "We couldn't find that. It may have been deleted, or the address may be wrong."
    : "That didn't work. Check your connection and try again.");
};

/** Field errors from a refused save, or a plain message for anything else. */
export function saveErrors(error: unknown): FieldErrors {
  const data = (error as { data?: { errors?: FieldErrors; detail?: string } } | undefined)?.data;
  return data?.errors ?? { '': [data?.detail ?? "That didn't save. Check your connection and try again."] };
}

export const makeStore = () =>
  configureStore({
    reducer: { [staffApi.reducerPath]: staffApi.reducer, notices: notices.reducer, signedOut: signedOut.reducer, fetching: files.reducer },
    middleware: (getDefault) => getDefault().concat(staffApi.middleware),
  });

export type State = ReturnType<ReturnType<typeof makeStore>['getState']>;

export const {
  useSectionQuery, useRecordQuery, useChoicesQuery, useSaveRecordMutation, useRunActionMutation, useDeletionQuery, useBillMembersQuery, useAttentionQuery, useCalendarQuery,
  useBillingQuery, useSendRemindersMutation, useReportProblemMutation, useModulesQuery, useCheckImportMutation,
  useConfirmImportMutation, usePermissionsQuery, useSetPermissionMutation,
  useSignInMutation, useSignOutMutation, useChangePasswordMutation, useForgotPasswordMutation, useResetLinkQuery, useResetPasswordMutation,
  useSessionQuery, useDashboardQuery, useSearchQuery, useOpenChargesQuery, useRecordPaymentMutation,
  useAudiencesQuery, useDraftAnnouncementMutation,
} = staffApi;
