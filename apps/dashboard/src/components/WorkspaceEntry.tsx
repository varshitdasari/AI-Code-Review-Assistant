import { FormEvent, useMemo, useState } from 'react';
import { KeyRound, LockKeyhole, ShieldCheck, Users } from 'lucide-react';
import { ApiError, workspaceAuthApi } from '../lib/api';

type Props = { onAuthenticated: () => Promise<void>; initialError?: string };
type Stage = 'login' | 'mfa-setup' | 'mfa-verify' | 'invite' | 'recovery';

export default function WorkspaceEntry({ onAuthenticated, initialError = '' }: Props) {
  const inviteToken = useMemo(() => new URLSearchParams(window.location.search).get('token') ?? '', []);
  const [stage, setStage] = useState<Stage>(inviteToken ? 'invite' : 'login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [ticket, setTicket] = useState('');
  const [manualSecret, setManualSecret] = useState('');
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [error, setError] = useState(initialError);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); }
    catch (value) { setError(value instanceof ApiError ? value.message : 'The request could not be completed.'); }
    finally { setBusy(false); }
  }

  async function login(event: FormEvent) {
    event.preventDefault();
    await run(async () => {
      const result = await workspaceAuthApi.login(username, password);
      setTicket(result.mfa_ticket);
      if (result.status === 'mfa_setup_required') {
        const setup = await workspaceAuthApi.setupMfa(result.mfa_ticket);
        setManualSecret(setup.manual_secret);
        setStage('mfa-setup');
      } else setStage('mfa-verify');
    });
  }

  async function verify(event: FormEvent) {
    event.preventDefault();
    await run(async () => {
      const result = await workspaceAuthApi.verifyMfa(ticket, code.trim());
      if (result.recovery_codes?.length) {
        setRecoveryCodes(result.recovery_codes);
        setStage('recovery');
        return;
      }
      await onAuthenticated();
    });
  }

  async function acceptInvite(event: FormEvent) {
    event.preventDefault();
    await run(async () => {
      await workspaceAuthApi.acceptInvitation({ token: inviteToken, username, display_name: displayName, password });
      window.history.replaceState({}, '', '/');
      setStage('login');
      setPassword('');
      setError('Account created. Sign in and complete authenticator-app setup.');
    });
  }

  if (stage === 'recovery') return (
    <main className="workspace-entry-screen"><section className="workspace-entry-card">
      <div className="brand-mark"><ShieldCheck size={23} /></div><div className="eyebrow">SAVE THESE ONCE</div>
      <h1>Your recovery codes</h1><p>Store these codes somewhere private and secure. Each code can be used once if you cannot access your authenticator.</p>
      <div className="recovery-code-grid">{recoveryCodes.map((item) => <code key={item}>{item}</code>)}</div>
      <button className="button-primary full-width" onClick={() => { void onAuthenticated(); }} type="button">I saved my codes — continue</button>
    </section></main>
  );

  return <main className="workspace-entry-screen"><section className="workspace-entry-card">
    <div className="brand-mark"><ShieldCheck size={23} /></div>
    <div className="eyebrow">PRIVATE COMPANY WORKSPACE</div>
    {stage === 'login' && <>
      <h1>Sign in to your workspace</h1><p>Use your individual company account. Two-factor authentication is required.</p>
      <form className="workspace-form" onSubmit={login}>
        <label>Username or email<input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></label>
        <label>Password<input autoComplete="current-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        <button className="button-primary full-width" disabled={busy} type="submit"><LockKeyhole size={16} />{busy ? 'Signing in…' : 'Continue securely'}</button>
      </form><p className="entry-footnote">New team members must use the invitation link provided by a workspace administrator.</p>
    </>}
    {stage === 'invite' && <>
      <h1>Join your team</h1><p>Create an individual account using the invitation link from your workspace administrator.</p>
      <form className="workspace-form" onSubmit={acceptInvite}>
        <label>Display name<input autoComplete="name" value={displayName} onChange={(e) => setDisplayName(e.target.value)} required minLength={2} /></label>
        <label>Username<input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} /></label>
        <label>Password<input autoComplete="new-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={12} /></label>
        <button className="button-primary full-width" disabled={busy || !inviteToken} type="submit">{busy ? 'Creating account…' : 'Create account'}</button>
      </form>
    </>}
    {stage === 'mfa-setup' && <>
      <h1>Set up authenticator</h1><p>Open an authenticator app, add a new account and enter this setup key manually.</p>
      <div className="secret-block"><span>Authenticator setup key</span><code>{manualSecret}</code></div>
      <form className="workspace-form" onSubmit={verify}>
        <label>Six-digit authenticator code<input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required minLength={6} maxLength={6} /></label>
        <button className="button-primary full-width" disabled={busy} type="submit">{busy ? 'Verifying…' : 'Verify and enable MFA'}</button>
      </form>
    </>}
    {stage === 'mfa-verify' && <>
      <h1>Verify your identity</h1><p>Enter the current six-digit code from your authenticator app. A saved recovery code can also be used.</p>
      <form className="workspace-form" onSubmit={verify}>
        <label>Authenticator or recovery code<input autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required minLength={6} maxLength={64} /></label>
        <button className="button-primary full-width" disabled={busy} type="submit"><KeyRound size={16} />{busy ? 'Verifying…' : 'Verify and sign in'}</button>
      </form>
    </>}
    {error && <div className={error.startsWith('Account created') ? 'notice-success' : 'field-error'} role="alert">{error}</div>}
    <div className="entry-security"><Users size={15} /> Individual accounts · Secure session cookies · MFA protected</div>
  </section></main>;
}
