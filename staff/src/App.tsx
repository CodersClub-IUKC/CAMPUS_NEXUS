import { ThemeProvider } from '@mui/material/styles';
import { useLayoutEffect, useMemo } from 'react';
import { Link, Navigate, Route, Routes, useParams } from 'react-router-dom';
import { useDashboardQuery, useSessionQuery } from './api';
import { LoadingRing } from './components/Loading';
import { Notices } from './components/Notices';
import { SignInAgain } from './components/SignInAgain';
import { Bar, Shell } from './components/Shell';
import { AssociationAdmin } from './pages/AssociationAdmin';
import { Dean } from './pages/Dean';
import { Guild } from './pages/Guild';
import { Billing } from './pages/Billing';
import { Calendar } from './pages/Calendar';
import { ImportExport } from './pages/ImportExport';
import { ReportProblem } from './pages/ReportProblem';
import { SetPassword } from './pages/SetPassword';
import { Settings } from './pages/Settings';
import { ChangePassword } from './pages/ChangePassword';
import { ForgotPassword, ResetPassword, SignIn } from './pages/SignIn';
import { BillMembers } from './pages/BillMembers';
import { RecordPage } from './pages/RecordPage';
import { SectionPage } from './pages/SectionPage';
import { Superuser } from './pages/Superuser';
import { useMode } from './mode';
import { applyColors, buildTheme, CAMPUS } from './theme';
import type { Session } from './types';

function Problem({ retry }: { retry: () => void }) {
  return (
    <div className="message" role="alert">
      <h1>We couldn't load this page</h1>
      <p>Check your connection, then try again.</p>
      <button type="button" className="button solid" onClick={retry}>Try again</button>
    </div>
  );
}

function DashboardPage({ session }: { session: Session }) {
  const { data, isError, refetch } = useDashboardQuery(undefined, { refetchOnFocus: true });
  if (isError && !data) return <Shell session={session}><Problem retry={refetch} /></Shell>;
  if (!data) return <Shell session={session}><p className="loading" role="status">Loading your dashboard</p></Shell>;
  switch (data.role) {
    case 'superuser': return <Superuser session={session} data={data.data} />;
    case 'dean': return <Dean session={session} data={data.data} />;
    case 'guild': return <Guild session={session} data={data.data} />;
    case 'association_admin': return <AssociationAdmin session={session} data={data.data} />;
    default:
      return (
        <Shell session={session}>
          <div className="message">
            <h1>Your account has no role yet</h1>
            <p>Ask a superuser to make you a Dean, Guild or Association Admin. Your dashboard appears here once they do.</p>
          </div>
        </Shell>
      );
  }
}

/** An address copied from the classic admin, such as auth/user/5/change/, leads to the same page here. */
function ClassicAddress() {
  const [section = '', id, page] = (useParams()['*'] ?? '').split('/').filter(Boolean);
  const to = ['', section, id === 'add' ? 'new' : id, page === 'password' ? page : undefined].filter((part) => part !== undefined).join('/');
  return <Navigate to={to} replace />;
}

/** Pages that need nobody signed in. Everything else waits for a session. */
export function App() {
  return (
    <><LoadingRing /><Routes>
      <Route path="forgot-password" element={<ForgotPassword />} />
      <Route path="reset-password/:uid/:token" element={<ResetPassword />} />
      <Route path="*" element={<Workspace />} />
    </Routes></>
  );
}

function Workspace() {
  const { data: session, isError, error, refetch } = useSessionQuery();
  const mode = useMode();
  const theme = useMemo(() => buildTheme(session?.theme ?? CAMPUS, mode), [session, mode]);
  useLayoutEffect(() => { if (session) applyColors(session.theme); }, [session]);
  const status = (error as { status?: number } | undefined)?.status;
  if (!session && (status === 401 || status === 403)) return <SignIn wrongAccount={status === 403} />;
  return (
    <ThemeProvider theme={theme}>
      {isError && !session && <div className="sheet alone"><Problem retry={refetch} /></div>}
      {session && (
        <Bar session={session}><Routes>
          <Route index element={<DashboardPage session={session} />} />
          <Route path="calendar" element={<Calendar session={session} />} />
          <Route path="billing" element={<Billing session={session} />} />
          <Route path="import-export" element={<ImportExport session={session} />} />
          <Route path="report-a-problem" element={<ReportProblem session={session} />} />
          <Route path="password" element={<ChangePassword session={session} />} />
          <Route path="settings" element={<Settings session={session} />} />
          <Route path="user/:id/password" element={<SetPassword session={session} />} />
          <Route path="auth/*" element={<ClassicAddress />} />
          <Route path="campus_nexus/*" element={<ClassicAddress />} />
          <Route path="bill/:id/attach" element={<BillMembers session={session} />} />
          <Route path=":section" element={<SectionPage session={session} />} />
          <Route path=":section/:id" element={<RecordPage session={session} />} />
          <Route
            path="*"
            element={
              <Shell session={session}>
                <div className="message"><h1>That page doesn't exist</h1><p><Link to="/">Go to your dashboard</Link></p></div>
              </Shell>
            }
          />
        </Routes></Bar>
      )}
      <Notices />
      {session && <SignInAgain session={session} />}
    </ThemeProvider>
  );
}
