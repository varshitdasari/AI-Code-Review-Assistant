import { Activity, BarChart3, FolderGit2, Gauge, GitPullRequest, Hash, ShieldCheck, Users, Workflow, X, Settings } from 'lucide-react';
import { NavLink } from 'react-router-dom';

const links = [
  { to: '/', label: 'Overview', icon: Gauge, end: true },
  { to: '/reviews', label: 'Pull request reviews', icon: GitPullRequest },
  { to: '/repositories', label: 'Repositories', icon: FolderGit2 },
  { to: '/hotspots', label: 'File hotspots', icon: Activity },
  { to: '/evaluations', label: 'Evaluations', icon: BarChart3, beta: true },
  { to: '/chat', label: 'Team chat', icon: Hash },
  { to: '/team', label: 'Team & access', icon: Users, adminOnly: true },
  { to: '/settings', label: 'Security settings', icon: Settings },
];

type Props = { open: boolean; onClose: () => void; workspaceName: string; role: string };

export default function Sidebar({ open, onClose, workspaceName, role }: Props) {
  const visibleLinks = links.filter((link) => !link.adminOnly || role === 'owner' || role === 'workspace_admin');
  const initials = workspaceName.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') || 'WS';
  return <>
    {open ? <button aria-label="Close navigation" className="sidebar-scrim" onClick={onClose} type="button" /> : null}
    <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}>
      <div className="brand-lockup"><div className="brand-mark"><ShieldCheck size={21} /></div><div><div className="brand-name">Review<span>Ops</span></div><div className="brand-caption">AI CODE INTELLIGENCE</div></div><button className="icon-button mobile-close" onClick={onClose} aria-label="Close menu" type="button"><X size={18} /></button></div>
      <div className="workspace-switcher"><div className="workspace-avatar">{initials}</div><div className="min-w-0"><div className="workspace-name">{workspaceName}</div><div className="workspace-subtitle">Private company workspace</div></div><Workflow size={16} className="ml-auto text-slate-500" /></div>
      <div className="nav-label">WORKSPACE</div>
      <nav className="nav-list" aria-label="Main navigation">
        {visibleLinks.map(({ to, label, icon: Icon, end, beta }) => <NavLink key={to} to={to} end={end} onClick={onClose} className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}><Icon size={18} strokeWidth={1.8} /><span>{label}</span>{beta ? <span className="nav-tag">BETA</span> : null}</NavLink>)}
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-status"><span className="status-dot" /><span>Workspace connected</span></div><div className="sidebar-footnote">Review intelligence and team collaboration.</div></div>
    </aside>
  </>;
}
