import type {
  EvaluationListResponse, EvaluationRun, HotspotFilters, HotspotResponse, Overview,
  Repository, ReviewDetail, ReviewFilters, ReviewListResponse,
} from '../types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.name = 'ApiError'; this.status = status; }
}

function readCookie(name: string): string | null {
  const prefix = `${encodeURIComponent(name)}=`;
  const entry = document.cookie.split('; ').find((part) => part.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : null;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has('Accept')) headers.set('Accept', 'application/json');
  const method = (init.method ?? 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = readCookie('workspace_csrf');
    if (csrf && !headers.has('X-CSRF-Token')) headers.set('X-CSRF-Token', csrf);
  }
  const response = await fetch(path, { ...init, method, credentials: 'include', headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    const message = Array.isArray(body?.detail)
      ? body.detail
          .map((item: { loc?: unknown[]; msg?: string }) => {
            const field = Array.isArray(item.loc) ? String(item.loc[item.loc.length - 1] ?? 'field') : 'field';
            return `${field}: ${item.msg ?? 'invalid'}`;
          })
          .join(', ')
      : typeof body?.detail === 'string'
        ? body.detail
        : `API request failed (${response.status})`;
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type WorkspaceUser = {
  id: number; username: string; email: string; display_name: string;
  mfa_enabled: boolean; last_login_at: string | null;
};
export type WorkspaceSessionUser = {
  user: WorkspaceUser;
  workspace: { id: number; name: string; slug: string };
  role: 'owner' | 'workspace_admin' | 'reviewer' | 'viewer';
  session_expires_at: string;
  session_id: number;
};
export type MfaTicketResult = { status: string; mfa_ticket: string; message: string; expires_in_seconds: number };
export type MfaSetupResult = { status: string; manual_secret: string; otpauth_uri: string; digits: number; period_seconds: number };
export type MfaVerifyResult = {
  status: string; user: { id: number; username: string; email: string; display_name: string };
  workspace: { id: number; name: string; slug: string }; role: WorkspaceSessionUser['role'];
  csrf_token: string; recovery_codes?: string[]; recovery_codes_notice?: string;
};

export const workspaceAuthApi = {
  me: () => request<WorkspaceSessionUser>('/api/v1/workspace-auth/me'),
  login: (username_or_email: string, password: string) => request<MfaTicketResult>('/api/v1/workspace-auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username_or_email, password }),
  }),
  setupMfa: (ticket: string) => request<MfaSetupResult>('/api/v1/workspace-auth/mfa/setup', {
    method: 'POST', headers: { Authorization: `Bearer ${ticket}` },
  }),
  verifyMfa: (ticket: string, code: string) => request<MfaVerifyResult>('/api/v1/workspace-auth/mfa/verify', {
    method: 'POST', headers: { Authorization: `Bearer ${ticket}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ code }),
  }),
  logout: () => request<{ status: string }>('/api/v1/workspace-auth/logout', { method: 'POST' }),
  acceptInvitation: (payload: { token: string; username: string; display_name: string; password: string }) =>
    request<{ status: string; role: string }>('/api/v1/workspace-auth/invitations/accept', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    }),
};

export type WorkspaceMember = {
  user_id: number; username: string; email: string; display_name: string; role: string;
  membership_status: string; account_active: boolean; mfa_enabled: boolean;
  created_at: string; last_login_at: string | null;
};
export type WorkspacePerson = { id: number; username: string; display_name: string; role: string };
export type WorkspaceChannel = {
  id: number; name: string; slug: string; type: 'public' | 'private' | 'direct';
  created_at: string; participants: Array<{ id: number; username: string; display_name: string }>;
};
export type WorkspaceMessage = {
  id: number; channel_id: number; sender: { id: number; username: string; display_name: string };
  body: string; created_at: string;
};
export type PresenceItem = {
  user_id: number; username: string; display_name: string; role: string;
  status: 'online' | 'offline'; last_seen_at: string | null;
};

export const workspaceApi = {
  members: () => request<{ items: WorkspaceMember[] }>('/api/v1/workspace-auth/members'),
  invite: (email: string, role: string) => request<{ id: number; email: string; role: string; invitation_token: string; expires_at: string }>('/api/v1/workspace-auth/invitations', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, role }),
  }),
  invitations: () => request<{ items: Array<{ id: number; email: string; role: string; status: string; expires_at: string }> }>('/api/v1/workspace-auth/invitations'),
  resendInvitation: (id: number) => request<{ invitation_token: string }>(`/api/v1/workspace-auth/invitations/${id}/resend`, { method: 'POST' }),
  revokeInvitation: (id: number) => request<{ status: string }>(`/api/v1/workspace-auth/invitations/${id}`, { method: 'DELETE' }),
  deactivateMember: (id: number) => request<{ status: string }>(`/api/v1/workspace-auth/members/${id}/deactivate`, { method: 'POST' }),
  updateRole: (id: number, role: string) => request<{ status: string }>(`/api/v1/workspace/members/${id}/role`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role }),
  }),
  repositoryPermissions: () => request<{ items: Array<{ user_id: number; username: string; repository_id: number; repository: string; access_level: string }> }>('/api/v1/workspace/repository-permissions'),
  grantRepository: (user_id: number, repository_id: number, access_level: string) => request('/api/v1/workspace/repository-permissions', {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_id, repository_id, access_level }),
  }),
  revokeRepository: (user_id: number, repository_id: number) => request(`/api/v1/workspace/repository-permissions/${user_id}/${repository_id}`, { method: 'DELETE' }),
  audit: () => request<{ items: Array<{ id: number; action: string; actor: string; target_type: string | null; target_id: string | null; details: Record<string, unknown>; created_at: string }> }>('/api/v1/workspace/audit'),
  sessions: () => request<{ items: Array<{ id: number; created_at: string; last_seen_at: string; expires_at: string; user_agent: string | null; current: boolean }> }>('/api/v1/workspace-auth/sessions'),
  changePassword: (current_password: string, new_password: string) => request<{ status: string; other_sessions_revoked: boolean }>('/api/v1/workspace-auth/password/change', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password, new_password }),
  }),
  rotateRecoveryCodes: (code: string) => request<{ recovery_codes: string[]; notice: string }>('/api/v1/workspace-auth/mfa/recovery-codes/rotate', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code }),
  }),
  revokeSession: (id: number) => request<{ status: string }>(`/api/v1/workspace-auth/sessions/${id}`, { method: 'DELETE' }),
  revokeOtherSessions: () => request<{ status: string; sessions_revoked: number }>('/api/v1/workspace-auth/sessions/revoke-others', { method: 'POST' }),
  people: () => request<{ items: WorkspacePerson[] }>('/api/v1/workspace/chat/people'),
  channels: () => request<{ items: WorkspaceChannel[] }>('/api/v1/workspace/chat/channels'),
  createChannel: (name: string, isPrivate: boolean, member_user_ids: number[]) => request<{ id: number; name: string; slug: string; type: 'public' | 'private' }>('/api/v1/workspace/chat/channels', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, private: isPrivate, member_user_ids }),
  }),
  openDirect: (user_ids: number[]) => request<{ id: number; type: string }>('/api/v1/workspace/chat/direct', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_ids }),
  }),
  messages: (channelId: number) => request<{ items: WorkspaceMessage[]; has_more: boolean }>(`/api/v1/workspace/chat/channels/${channelId}/messages`),
  sendMessage: (channelId: number, body: string) => request<WorkspaceMessage>(`/api/v1/workspace/chat/channels/${channelId}/messages`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ body }),
  }),
  presence: () => request<{ items: PresenceItem[] }>('/api/v1/workspace/chat/presence'),
};

export type EvaluationFilters = { split?: 'dev' | 'holdout'; modelId?: string; limit?: number; offset?: number };
function queryFromValues(values: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== '') params.set(key, String(value)); });
  return params.toString();
}
function evaluationQuery(filters: EvaluationFilters = {}): string {
  return queryFromValues({ limit: filters.limit ?? 10, offset: filters.offset ?? 0, split: filters.split, model_id: filters.modelId });
}
function reviewQuery(filters: ReviewFilters = {}): string {
  return queryFromValues({ q: filters.q, repository: filters.repository, status: filters.status, severity: filters.severity,
    date_from: filters.dateFrom, date_to: filters.dateTo, limit: filters.limit ?? 25, offset: filters.offset ?? 0 });
}
function hotspotQuery(filters: HotspotFilters = {}): string {
  return queryFromValues({ repository: filters.repository, date_from: filters.dateFrom, date_to: filters.dateTo, limit: filters.limit ?? 50, offset: filters.offset ?? 0 });
}
export const dashboardApi = {
  overview: () => request<Overview>('/api/v1/dashboard/overview'),
  reviews: (filters: ReviewFilters = {}) => request<ReviewListResponse>(`/api/v1/dashboard/reviews?${reviewQuery(filters)}`),
  reviewDetail: (reviewId: number) => request<ReviewDetail>(`/api/v1/dashboard/reviews/${reviewId}`),
  repositories: () => request<{ items: Repository[]; count: number }>('/api/v1/dashboard/repositories'),
  hotspots: (filters: HotspotFilters = {}) => request<HotspotResponse>(`/api/v1/dashboard/hotspots?${hotspotQuery(filters)}`),
  evaluations: (filters: EvaluationFilters = {}) => request<EvaluationListResponse>(`/api/v1/dashboard/evaluations?${evaluationQuery(filters)}`),
  evaluationDetail: (runId: string) => request<EvaluationRun>(`/api/v1/dashboard/evaluations/${encodeURIComponent(runId)}`),
};