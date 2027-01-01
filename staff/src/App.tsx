import { ThemeProvider } from '@mui/material/styles';
import { useLayoutEffect, useMemo } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { useDashboardQuery, useSessionQuery } from './api';
import { Notices } from './components/Notices';
import { Shell } from './components/Shell';
import { AssociationAdmin } from './pages/AssociationAdmin';
import { Dean } from './pages/Dean';
import { Guild } from './pages/Guild';
import { Billing } from './pages/Billing';
import { Calendar } from './pages/Calendar';
import { ImportExport } from './pages/ImportExport';
import { ReportProblem } from './pages/ReportProblem';
import { Settings } from './pages/Settings';
import { BillMembers } from './pages/BillMembers';
import { RecordPage } from './pages/RecordPage';
import { SectionPage } from './pages/SectionPage';
import { Superuser } from './pages/Superuser';
import { applyColors, buildTheme } from './theme';
import type { Session } from './types';

function Problem({ retry }: { retry: () => void }) {
  return (
    <div className="message" role="alert">
      <h1>We couldn't load this page</h1>
      <p>Check your connection, then try again. The <a href="/admin/">classic admin</a> is still available.</p>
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

export function App() {
  const { data: session, isError, refetch } = useSessionQuery();
  const theme = useMemo(() => buildTheme(session?.theme ?? { accent: '#1b55e2', 'accent-strong': '#1443b8' }), [session]);
  useLayoutEffect(() => { if (session) applyColors(session.theme); }, [session]);
  return (
    <ThemeProvider theme={theme}>
      {isError && !session && <div className="sheet alone"><Problem retry={refetch} /></div>}
      {session && (
        <Routes>
          <Route index element={<DashboardPage session={session} />} />
          <Route path="calendar" element={<Calendar session={session} />} />
          <Route path="billing" element={<Billing session={session} />} />
          <Route path="import-export" element={<ImportExport session={session} />} />
          <Route path="report-a-problem" element={<ReportProblem session={session} />} />
          <Route path="settings" element={<Settings session={session} />} />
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
        </Routes>
      )}
      <Notices />
    </ThemeProvider>
  );
}
