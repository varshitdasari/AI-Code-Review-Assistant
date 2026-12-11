import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import WorkspaceEntry from './WorkspaceEntry';
import { workspaceAuthApi } from '../lib/api';

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error { status = 400; },
  workspaceAuthApi: { login: vi.fn(), setupMfa: vi.fn(), verifyMfa: vi.fn(), acceptInvitation: vi.fn() },
}));
const api = vi.mocked(workspaceAuthApi);

describe('workspace sign-in and MFA UI', () => {
  beforeEach(() => { vi.clearAllMocks(); window.history.replaceState({}, '', '/'); });
  it('completes first-time MFA setup and shows one-time recovery codes', async () => {
    api.login.mockResolvedValue({ status: 'mfa_setup_required', mfa_ticket: 'short-ticket', message: 'Setup', expires_in_seconds: 600 });
    api.setupMfa.mockResolvedValue({ status: 'setup_pending', manual_secret: 'ABCDEF234567', otpauth_uri: 'otpauth://example', digits: 6, period_seconds: 30 });
    api.verifyMfa.mockResolvedValue({ status: 'authenticated', user: { id: 1, username: 'owner', email: 'owner@example.com', display_name: 'Owner' }, workspace: { id: 1, name: 'Company', slug: 'company' }, role: 'owner', csrf_token: 'csrf', recovery_codes: ['RECOVERY-ONE'], recovery_codes_notice: 'Save' });
    const onAuthenticated = vi.fn().mockResolvedValue(undefined);
    render(<WorkspaceEntry onAuthenticated={onAuthenticated} />);
    fireEvent.change(screen.getByLabelText(/username or email/i), { target: { value: 'owner' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'Password123456' } });
    fireEvent.click(screen.getByRole('button', { name: /continue securely/i }));
    expect(await screen.findByText('ABCDEF234567')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/six-digit authenticator code/i), { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: /verify and enable mfa/i }));
    expect(await screen.findByText('RECOVERY-ONE')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /i saved my codes/i }));
    await waitFor(() => expect(onAuthenticated).toHaveBeenCalledOnce());
  });
});
