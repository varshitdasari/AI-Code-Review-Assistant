import { FormEvent, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, ShieldCheck, Smartphone } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { ApiError, workspaceApi } from '../lib/api';
import { ErrorState, LoadingState } from '../components/QueryStates';

export default function SecuritySettings() {
  const queryClient = useQueryClient();
  const sessionsQuery = useQuery({ queryKey: ['workspace-sessions'], queryFn: workspaceApi.sessions });
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [authCode, setAuthCode] = useState('');
  const [codes, setCodes] = useState<string[]>([]);
  const [notice, setNotice] = useState('');
  const passwordMutation = useMutation({
    mutationFn: () => workspaceApi.changePassword(currentPassword, newPassword),
    onSuccess: async () => { setCurrentPassword(''); setNewPassword(''); setNotice('Password changed. Other active sessions have been revoked.'); await queryClient.invalidateQueries({ queryKey: ['workspace-sessions'] }); },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Password could not be changed.'),
  });
  const recoveryMutation = useMutation({
    mutationFn: () => workspaceApi.rotateRecoveryCodes(authCode),
    onSuccess: (result) => { setCodes(result.recovery_codes); setAuthCode(''); setNotice(result.notice); },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Recovery codes could not be rotated.'),
  });
  const revokeMutation = useMutation({
    mutationFn: (id: number) => workspaceApi.revokeSession(id),
    onSuccess: async () => { setNotice('Session revoked.'); await queryClient.invalidateQueries({ queryKey: ['workspace-sessions'] }); },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Session could not be revoked.'),
  });
  const revokeOthersMutation = useMutation({
    mutationFn: () => workspaceApi.revokeOtherSessions(),
    onSuccess: async (result) => { setNotice(`${result.sessions_revoked} other session(s) revoked.`); await queryClient.invalidateQueries({ queryKey: ['workspace-sessions'] }); },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Other sessions could not be revoked.'),
  });
  function changePassword(event: FormEvent) { event.preventDefault(); passwordMutation.mutate(); }
  function rotateCodes(event: FormEvent) { event.preventDefault(); recoveryMutation.mutate(); }
  return <>
    <PageHeader eyebrow="ACCOUNT SECURITY" title="Security settings" description="Manage your password, authenticator recovery codes and active workspace sessions." />
    <div className="settings-grid">
      <section className="panel settings-card"><div className="section-heading-row"><div><h2>Change password</h2><p>Use a unique password that is at least 12 characters long.</p></div><KeyRound size={19} /></div>
        <form className="workspace-form" onSubmit={changePassword}><label>Current password<input type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label><label>New password<input type="password" autoComplete="new-password" minLength={12} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label><button className="button-primary" disabled={passwordMutation.isPending} type="submit">Update password</button></form>
      </section>
      <section className="panel settings-card"><div className="section-heading-row"><div><h2>Authenticator recovery codes</h2><p>Enter your current authenticator code to replace your recovery codes.</p></div><Smartphone size={19} /></div>
        <form className="workspace-form" onSubmit={rotateCodes}><label>Current six-digit authenticator code<input inputMode="numeric" autoComplete="one-time-code" value={authCode} onChange={(event) => setAuthCode(event.target.value)} minLength={6} maxLength={6} required /></label><button className="button-secondary" disabled={recoveryMutation.isPending} type="submit">Generate new recovery codes</button></form>
        {codes.length > 0 && <div className="settings-recovery"><strong>New recovery codes — shown once</strong><div className="recovery-code-grid">{codes.map((code) => <code key={code}>{code}</code>)}</div><button className="button-secondary" onClick={() => { void navigator.clipboard.writeText(codes.join('\n')).then(() => setNotice('Recovery codes copied.')).catch(() => setNotice('Select and copy the codes manually.')); }} type="button">Copy codes</button></div>}
      </section>
    </div>
    <section className="panel settings-card"><div className="section-heading-row"><div><h2>Active sessions</h2><p>Review where your account is currently signed in. Your current session is marked.</p></div><ShieldCheck size={19} /></div>
      <div className="session-actions"><button className="button-secondary" onClick={() => revokeOthersMutation.mutate()} disabled={revokeOthersMutation.isPending} type="button">Revoke all other sessions</button></div>
      {sessionsQuery.isLoading ? <LoadingState message="Loading sessions…" /> : sessionsQuery.isError ? <ErrorState message="Sessions could not be loaded." onRetry={() => void sessionsQuery.refetch()} /> : <div className="table-wrap"><table><thead><tr><th>Device / browser</th><th>Last seen</th><th>Expires</th><th>Status</th><th>Action</th></tr></thead><tbody>
        {(sessionsQuery.data?.items ?? []).map((session) => <tr key={session.id}><td>{session.user_agent || 'Unknown device'}</td><td>{new Date(session.last_seen_at).toLocaleString()}</td><td>{new Date(session.expires_at).toLocaleString()}</td><td>{session.current ? 'Current session' : 'Active'}</td><td>{session.current ? '—' : <button className="text-danger-button" onClick={() => revokeMutation.mutate(session.id)} type="button">Revoke</button>}</td></tr>)}
        {(sessionsQuery.data?.items ?? []).length === 0 && <tr><td colSpan={5}>No active sessions.</td></tr>}
      </tbody></table></div>}
    </section>
    {notice && <div className="notice-inline" role="status">{notice}</div>}
  </>;
}
