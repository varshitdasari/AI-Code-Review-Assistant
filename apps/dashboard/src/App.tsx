import { lazy, Suspense, useEffect, useState } from 'react';
import { Bell, CircleHelp, Menu, Sparkles } from 'lucide-react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import Sidebar from './components/Sidebar';
import { LoadingState } from './components/QueryStates';
import WorkspaceEntry from './components/WorkspaceEntry';
import { ApiError, workspaceAuthApi, type WorkspaceSessionUser } from './lib/api';

const OverviewPage = lazy(() => import('./pages/Overview'));
const ReviewsPage = lazy(() => import('./pages/Reviews'));
const ReviewDetailPage = lazy(() => import('./pages/ReviewDetail'));
const RepositoriesPage = lazy(() => import('./pages/Repositories'));
const HotspotsPage = lazy(() => import('./pages/Hotspots'));
const EvaluationsPage = lazy(() => import('./pages/Evaluations'));
const EvaluationDetailPage = lazy(() => import('./pages/EvaluationDetail'));
const WorkspaceChatPage = lazy(() => import('./pages/WorkspaceChat'));
const TeamManagementPage = lazy(() => import('./pages/TeamManagement'));
const SecuritySettingsPage = lazy(() => import('./pages/SecuritySettings'));

const pageTitles = [
  { prefix: '/reviews/', title: 'Review details' }, { prefix: '/reviews', title: 'Pull request reviews' },
  { prefix: '/repositories', title: 'Repositories' }, { prefix: '/hotspots', title: 'File hotspots' },
  { prefix: '/evaluations/', title: 'Evaluation details' }, { prefix: '/evaluations', title: 'Evaluations' },
  { prefix: '/chat', title: 'Team chat' }, { prefix: '/team', title: 'Team & access' }, { prefix: '/settings', title: 'Security settings' }, { prefix: '/', title: 'Overview' },
];
function getPageTitle(pathname: string) { return pageTitles.find(({ prefix }) => prefix === '/' ? pathname === '/' : pathname.startsWith(prefix))?.title ?? 'Overview'; }
function wsUrl(path: string) { return `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}${path}`; }

function PresenceHeartbeat() {
  useEffect(() => {
    let socket: WebSocket | null = null;
    let heartbeat: number | undefined;
    let reconnect: number | undefined;
    let stopped = false;
    const connect = () => {
      if (stopped) return;
      socket = new WebSocket(wsUrl('/ws/workspace/presence'));
      socket.onopen = () => {
        socket?.send(JSON.stringify({ type: 'heartbeat' }));
        heartbeat = window.setInterval(() => { if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'heartbeat' })); }, 20000);
      };
      socket.onclose = () => {
        if (heartbeat !== undefined) window.clearInterval(heartbeat);
        if (!stopped) reconnect = window.setTimeout(connect, 5000);
      };
      socket.onerror = () => socket?.close();
    };
    connect();
    return () => { stopped = true; if (heartbeat !== undefined) window.clearInterval(heartbeat); if (reconnect !== undefined) window.clearTimeout(reconnect); socket?.close(); };
  }, []);
  return null;
}

function DashboardShell({ session, onLogout }: { session: WorkspaceSessionUser; onLogout: () => void }) {
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const pageTitle = getPageTitle(location.pathname);
  const initials = session.user.display_name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || session.user.username.slice(0, 2).toUpperCase();
  return <div className="app-shell">
    <PresenceHeartbeat />
    <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} workspaceName={session.workspace.name} role={session.role} />
    <div className="main-column">
      <header className="topbar"><div className="topbar-left"><button className="icon-button menu-trigger" onClick={() => setSidebarOpen(true)} aria-label="Open navigation" type="button"><Menu size={20} /></button><span className="breadcrumb">{session.workspace.name}</span><span className="breadcrumb-separator">/</span><strong>{pageTitle}</strong></div>
        <div className="topbar-right"><span className="environment-label"><span /> PRIVATE WORKSPACE</span><button className="icon-button" title="Help" aria-label="Help" type="button"><CircleHelp size={18} /></button><button className="icon-button" title="Notifications" aria-label="Notifications" type="button"><Bell size={18} /></button>
          <div className="user-chip" title={`Signed in as @${session.user.username}`}><span className="user-chip-initials">{initials}</span><span className="user-chip-copy"><strong>{session.user.display_name}</strong><small>@{session.user.username} · {session.role.replace('_', ' ')}</small></span></div>
          <button className="disconnect-button" onClick={onLogout} type="button">Sign out</button>
        </div>
      </header>
      <main className="page-content"><div className="welcome-strip"><div className="welcome-icon"><Sparkles size={16} /></div><span>AI Code Review Assistant</span><span className="welcome-separator">•</span><span className="welcome-secondary">{session.workspace.name} · Team workspace</span></div>
        <Suspense fallback={<LoadingState message="Loading workspace page…" />}><Routes>
          <Route path="/" element={<OverviewPage />} /><Route path="/reviews" element={<ReviewsPage />} /><Route path="/reviews/:id" element={<ReviewDetailPage />} /><Route path="/hotspots" element={<HotspotsPage />} /><Route path="/evaluations" element={<EvaluationsPage />} /><Route path="/evaluations/:runId" element={<EvaluationDetailPage />} /><Route path="/repositories" element={<RepositoriesPage />} /><Route path="/chat" element={<WorkspaceChatPage role={session.role} />} />
          <Route path="/team" element={<TeamManagementPage role={session.role} currentUserId={session.user.id} />} /><Route path="/settings" element={<SecuritySettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes></Suspense>
      </main>
      <footer className="app-footer"><span>REVIEWOPS <span className="footer-dot">•</span> PRIVATE WORKSPACE</span><span>Protected by workspace accounts and MFA</span></footer>
    </div>
  </div>;
}

export default function App() {
  const queryClient = useQueryClient();
  const [session, setSession] = useState<WorkspaceSessionUser | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [authError, setAuthError] = useState('');
  useEffect(() => {
    let active = true;
    workspaceAuthApi.me().then((current) => { if (active) setSession(current); })
      .catch((error: unknown) => { if (!active) return; if (error instanceof ApiError && error.status !== 401) setAuthError(error.message); setSession(null); })
      .finally(() => { if (active) setCheckingSession(false); });
    return () => { active = false; };
  }, []);
  async function refreshSession() { const current = await workspaceAuthApi.me(); setSession(current); setAuthError(''); await queryClient.invalidateQueries(); }
  async function handleLogout() {
    try { await workspaceAuthApi.logout(); setSession(null); setAuthError(''); queryClient.clear(); }
    catch (error) { setAuthError(error instanceof Error ? error.message : 'Sign out could not be confirmed.'); }
  }
  if (checkingSession) return <div className="connect-screen"><LoadingState message="Checking your workspace session…" /></div>;
  if (!session) return <WorkspaceEntry onAuthenticated={refreshSession} initialError={authError} />;
  return <><DashboardShell session={session} onLogout={handleLogout} />{authError && <div className="global-auth-error" role="alert">{authError}<button onClick={() => setAuthError('')} type="button">Dismiss</button></div>}</>;
}
