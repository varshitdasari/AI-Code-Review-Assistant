import { FormEvent, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, Clipboard, MailPlus, ShieldCheck, Users } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { ApiError, dashboardApi, workspaceApi, type WorkspaceMember } from '../lib/api';
import { LoadingState, ErrorState } from '../components/QueryStates';

type Props = { role: string; currentUserId: number };
type Tab = 'members' | 'access' | 'activity';

export default function TeamManagement({ role, currentUserId }: Props) {
  const queryClient = useQueryClient();
  const manager = role === 'owner' || role === 'workspace_admin';
  const owner = role === 'owner';
  const [tab, setTab] = useState<Tab>('members');
  const [email, setEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('reviewer');
  const [inviteUrl, setInviteUrl] = useState('');
  const [notice, setNotice] = useState('');
  const [grantUserId, setGrantUserId] = useState('');
  const [grantRepositoryId, setGrantRepositoryId] = useState('');
  const [grantLevel, setGrantLevel] = useState('read');
  const membersQuery = useQuery({ queryKey: ['workspace-members'], queryFn: workspaceApi.members, enabled: manager });
  const invitationsQuery = useQuery({ queryKey: ['workspace-invitations'], queryFn: workspaceApi.invitations, enabled: manager });
  const presenceQuery = useQuery({ queryKey: ['workspace-presence'], queryFn: workspaceApi.presence, enabled: manager, refetchInterval: 10000 });
  const repositoriesQuery = useQuery({ queryKey: ['dashboard-repositories'], queryFn: dashboardApi.repositories, enabled: manager && tab === 'access' });
  const permissionsQuery = useQuery({ queryKey: ['workspace-repository-permissions'], queryFn: workspaceApi.repositoryPermissions, enabled: manager && tab === 'access' });
  const auditQuery = useQuery({ queryKey: ['workspace-audit'], queryFn: workspaceApi.audit, enabled: manager && tab === 'activity' });

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['workspace-members'] }),
      queryClient.invalidateQueries({ queryKey: ['workspace-invitations'] }),
      queryClient.invalidateQueries({ queryKey: ['workspace-presence'] }),
      queryClient.invalidateQueries({ queryKey: ['workspace-repository-permissions'] }),
      queryClient.invalidateQueries({ queryKey: ['workspace-audit'] }),
    ]);
  };
  const inviteMutation = useMutation({
    mutationFn: () => workspaceApi.invite(email, inviteRole),
    onSuccess: async (result) => {
      const url = `${window.location.origin}/invite?token=${encodeURIComponent(result.invitation_token)}`;
      setInviteUrl(url); setEmail(''); setNotice('Invitation created. Copy the invitation link and share it securely with the intended teammate.'); await refresh();
    },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Invitation could not be created.'),
  });
  const resendMutation = useMutation({
    mutationFn: (id: number) => workspaceApi.resendInvitation(id),
    onSuccess: async (result) => {
      const url = `${window.location.origin}/invite?token=${encodeURIComponent(result.invitation_token)}`;
      setInviteUrl(url); setNotice('A new invitation link was generated. The previous link is no longer valid.'); await refresh();
    },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Invitation could not be resent.'),
  });
  const roleMutation = useMutation({ mutationFn: ({ id, nextRole }: { id: number; nextRole: string }) => workspaceApi.updateRole(id, nextRole), onSuccess: refresh, onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Role could not be changed.') });
  const deactivateMutation = useMutation({ mutationFn: (id: number) => workspaceApi.deactivateMember(id), onSuccess: refresh, onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Member could not be deactivated.') });
  const grantMutation = useMutation({ mutationFn: () => workspaceApi.grantRepository(Number(grantUserId), Number(grantRepositoryId), grantLevel), onSuccess: async () => { setNotice('Repository access updated.'); await refresh(); await queryClient.invalidateQueries({ queryKey: ['workspace-repository-permissions'] }); }, onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Repository access could not be updated.') });
  const revokeMutation = useMutation({ mutationFn: ({ userId, repoId }: { userId: number; repoId: number }) => workspaceApi.revokeRepository(userId, repoId), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ['workspace-repository-permissions'] }); setNotice('Repository access revoked.'); }, onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Access could not be revoked.') });

  if (!manager) return <><PageHeader eyebrow="TEAM" title="Team" description="Your workspace membership and collaboration tools." /><div className="panel team-not-authorized"><ShieldCheck size={24} /><strong>Member administration is restricted</strong><span>Only the workspace owner and workspace administrators can manage accounts, invitations, access grants and presence.</span></div></>;
  if (membersQuery.isLoading) return <LoadingState message="Loading workspace members…" />;
  if (membersQuery.isError) return <ErrorState message="Workspace members could not be loaded." onRetry={() => void membersQuery.refetch()} />;

  const members = membersQuery.data?.items ?? [];
  const presence = presenceQuery.data?.items ?? [];
  const repositories = repositoriesQuery.data?.items ?? [];
  const permissions = permissionsQuery.data?.items ?? [];
  const inviteRoleOptions = owner ? ['workspace_admin', 'reviewer', 'viewer'] : ['reviewer', 'viewer'];

  function createInvite(event: FormEvent) { event.preventDefault(); inviteMutation.mutate(); }
  async function copyInvite() {
    if (!inviteUrl) return;
    try { await navigator.clipboard.writeText(inviteUrl); setNotice('Invitation link copied.'); }
    catch { setNotice('Clipboard access is unavailable. Select and copy the invitation link manually.'); }
  }
  function memberCanBeManaged(member: WorkspaceMember) {
    if (member.role === 'owner' || member.user_id === currentUserId) return false;
    if (!owner && member.role === 'workspace_admin') return false;
    return true;
  }

  return <>
    <PageHeader eyebrow="WORKSPACE ADMINISTRATION" title="Team & access" description="Manage individual accounts, repository permissions, invitations and team activity." />
    <div className="team-kpi-grid">
      <div className="panel team-kpi"><span>Active members</span><strong>{members.filter((item) => item.membership_status === 'active' && item.account_active).length}</strong></div>
      <div className="panel team-kpi"><span>Online now</span><strong>{presence.filter((item) => item.status === 'online').length}</strong></div>
      <div className="panel team-kpi"><span>Pending invitations</span><strong>{(invitationsQuery.data?.items ?? []).filter((item) => item.status === 'pending').length}</strong></div>
    </div>
    <div className="team-tabs" role="tablist" aria-label="Workspace administration tabs">
      <button className={tab === 'members' ? 'active' : ''} onClick={() => setTab('members')} type="button"><Users size={15} /> Members & invites</button>
      <button className={tab === 'access' ? 'active' : ''} onClick={() => setTab('access')} type="button"><ShieldCheck size={15} /> Repository access</button>
      <button className={tab === 'activity' ? 'active' : ''} onClick={() => setTab('activity')} type="button"><Activity size={15} /> Audit activity</button>
    </div>

    {tab === 'members' && <>
      <section className="panel team-section">
        <div className="section-heading-row"><div><h2>Invite a teammate</h2><p>Invitations are single-use links and expire automatically.</p></div><MailPlus size={20} /></div>
        <form className="invite-form" onSubmit={createInvite}>
          <label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="person@company.com" required /></label>
          <label>Role<select value={inviteRole} onChange={(event) => setInviteRole(event.target.value)}>{inviteRoleOptions.map((item) => <option key={item} value={item}>{item.replace('_', ' ')}</option>)}</select></label>
          <button className="button-primary" disabled={inviteMutation.isPending} type="submit">{inviteMutation.isPending ? 'Creating…' : 'Create invitation'}</button>
        </form>
        {inviteUrl && <div className="invite-link-box"><span>Share this link securely — it is only shown here once.</span><code>{inviteUrl}</code><button className="button-secondary" onClick={() => void copyInvite()} type="button"><Clipboard size={14} /> Copy link</button></div>}
      </section>
      <section className="panel team-section">
        <div className="section-heading-row"><div><h2>Workspace members</h2><p>Role changes are enforced by the API, not just this screen.</p></div><span className="count-chip">{members.length} accounts</span></div>
        <div className="table-wrap"><table><thead><tr><th>Member</th><th>Role</th><th>MFA</th><th>Last login</th><th>Actions</th></tr></thead><tbody>
          {members.map((member) => <tr key={member.user_id}><td><div className="member-cell"><strong>{member.display_name}</strong><span>@{member.username} · {member.email}</span></div></td>
            <td>{member.role.replace('_', ' ')}</td><td><span className={member.mfa_enabled ? 'security-state good' : 'security-state warning'}>{member.mfa_enabled ? 'Enabled' : 'Pending'}</span></td>
            <td>{member.last_login_at ? new Date(member.last_login_at).toLocaleDateString() : 'Never'}</td>
            <td>{memberCanBeManaged(member) ? <div className="member-actions"><select aria-label={`Role for ${member.username}`} value={member.role} onChange={(event) => roleMutation.mutate({ id: member.user_id, nextRole: event.target.value })}><option value="workspace_admin" disabled={!owner}>Workspace Admin</option><option value="reviewer">Reviewer</option><option value="viewer">Viewer</option></select>{owner && <button className="text-danger-button" disabled={deactivateMutation.isPending} onClick={() => { if (window.confirm(`Deactivate ${member.display_name}? Their active sessions will be revoked.`)) deactivateMutation.mutate(member.user_id); }} type="button">Deactivate</button>}</div> : <span className="muted-small">Protected</span>}</td>
          </tr>)}
          {!members.length && <tr><td colSpan={5}>No workspace members were found.</td></tr>}
        </tbody></table></div>
      </section>
      <section className="panel team-section">
        <div className="section-heading-row"><div><h2>Team presence</h2><p>Connection-based online status. Offline does not necessarily mean away.</p></div><span className="presence-refresh">Updates every 10 seconds</span></div>
        {presenceQuery.isError ? <p className="field-error">Presence service is currently unavailable.</p> : <div className="presence-grid">{presence.map((item) => <div className="presence-person" key={item.user_id}><span className={`presence-indicator ${item.status}`} /><div><strong>{item.display_name}</strong><span>@{item.username} · {item.role.replace('_', ' ')}</span><small>{item.status === 'online' ? 'Online now' : item.last_seen_at ? `Last seen ${new Date(item.last_seen_at).toLocaleString()}` : 'No recorded login'}</small></div></div>)}</div>}
      </section>
      <section className="panel team-section">
        <div className="section-heading-row"><div><h2>Invitations</h2><p>Pending, accepted, revoked and expired invitations.</p></div></div>
        {invitationsQuery.isLoading ? <LoadingState message="Loading invitations…" /> : <div className="table-wrap"><table><thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Expires</th><th>Actions</th></tr></thead><tbody>
          {(invitationsQuery.data?.items ?? []).map((invitation) => <tr key={invitation.id}><td>{invitation.email}</td><td>{invitation.role.replace('_', ' ')}</td><td>{invitation.status}</td><td>{new Date(invitation.expires_at).toLocaleDateString()}</td><td>{invitation.status === 'pending' ? <div className="member-actions"><button className="text-action-button" disabled={resendMutation.isPending} onClick={() => resendMutation.mutate(invitation.id)} type="button">Resend link</button><button className="text-danger-button" onClick={() => workspaceApi.revokeInvitation(invitation.id).then(refresh).catch((error) => setNotice(error instanceof Error ? error.message : 'Could not revoke invitation.'))} type="button">Revoke</button></div> : '—'}</td></tr>)}
          {(invitationsQuery.data?.items ?? []).length === 0 && <tr><td colSpan={5}>No invitations yet.</td></tr>}
        </tbody></table></div>}
      </section>
    </>}

    {tab === 'access' && <section className="panel team-section">
      <div className="section-heading-row"><div><h2>Repository permissions</h2><p>Reviewers and viewers only see repositories explicitly assigned to them.</p></div></div>
      <form className="invite-form" onSubmit={(event) => { event.preventDefault(); grantMutation.mutate(); }}>
        <label>Member<select value={grantUserId} onChange={(event) => setGrantUserId(event.target.value)} required><option value="">Select member</option>{members.filter((member) => member.role === 'reviewer' || member.role === 'viewer').map((member) => <option key={member.user_id} value={member.user_id}>{member.display_name} (@{member.username})</option>)}</select></label>
        <label>Repository<select value={grantRepositoryId} onChange={(event) => setGrantRepositoryId(event.target.value)} required><option value="">Select repository</option>{repositories.map((repo) => <option key={repo.id} value={repo.id}>{repo.full_name}</option>)}</select></label>
        <label>Access<select value={grantLevel} onChange={(event) => setGrantLevel(event.target.value)}><option value="read">Read</option><option value="write">Write</option><option value="admin">Admin</option></select></label>
        <button className="button-primary" disabled={!grantUserId || !grantRepositoryId || grantMutation.isPending} type="submit">Grant access</button>
      </form>
      {permissionsQuery.isLoading ? <LoadingState message="Loading repository grants…" /> : permissionsQuery.isError ? <ErrorState message="Repository permissions could not be loaded." onRetry={() => void permissionsQuery.refetch()} /> : <div className="table-wrap"><table><thead><tr><th>Member</th><th>Repository</th><th>Permission</th><th>Action</th></tr></thead><tbody>
        {permissions.map((item) => <tr key={`${item.user_id}-${item.repository_id}`}><td>@{item.username}</td><td>{item.repository}</td><td>{item.access_level}</td><td><button className="text-danger-button" onClick={() => revokeMutation.mutate({ userId: item.user_id, repoId: item.repository_id })} type="button">Revoke</button></td></tr>)}
        {!permissions.length && <tr><td colSpan={4}>No explicit repository permissions have been granted.</td></tr>}
      </tbody></table></div>}
    </section>}

    {tab === 'activity' && <section className="panel team-section"><div className="section-heading-row"><div><h2>Workspace audit log</h2><p>Recent administrative and account-security events.</p></div></div>
      {auditQuery.isLoading ? <LoadingState message="Loading audit events…" /> : auditQuery.isError ? <ErrorState message="Audit log could not be loaded." onRetry={() => void auditQuery.refetch()} /> : <div className="audit-list">{(auditQuery.data?.items ?? []).map((event) => <div className="audit-row" key={event.id}><span className="audit-dot" /><div><strong>{event.action.replace(/\./g, ' ')}</strong><span>{event.actor}{event.target_type ? ` · ${event.target_type} ${event.target_id ?? ''}` : ''}</span></div><time>{new Date(event.created_at).toLocaleString()}</time></div>)}{auditQuery.data?.items.length === 0 && <p className="muted-small">No audit events recorded yet.</p>}</div>}
    </section>}
    {notice && <div className="notice-inline" role="status">{notice}</div>}
  </>;
}
