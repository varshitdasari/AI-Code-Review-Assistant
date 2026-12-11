import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import App from './App';
import { ApiError, workspaceAuthApi } from './lib/api';
import { createQueryClient } from './lib/queryClient';

vi.mock('./lib/api', () => ({
  ApiError: class ApiError extends Error { status: number; constructor(message: string, status: number) { super(message); this.status = status; } },
  workspaceAuthApi: { me: vi.fn(), logout: vi.fn() },
}));
const meMock = vi.mocked(workspaceAuthApi.me);
function renderApp() {
  const queryClient = createQueryClient();
  queryClient.setDefaultOptions({ queries: { retry: false, gcTime: 0, staleTime: 0 } });
  return render(<QueryClientProvider client={queryClient}><BrowserRouter><App /></BrowserRouter></QueryClientProvider>);
}

describe('private workspace session gate', () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.restoreAllMocks());
  it('shows username and password sign-in when no workspace session exists', async () => {
    meMock.mockRejectedValue(new ApiError('Authentication required.', 401));
    renderApp();
    expect(await screen.findByRole('heading', { name: /sign in to your workspace/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/username or email/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^password$/i)).toBeInTheDocument();
  });
  it('shows a service error if the workspace session API is unavailable', async () => {
    meMock.mockRejectedValue(new ApiError('Service unavailable.', 503));
    renderApp();
    expect(await screen.findByRole('alert')).toHaveTextContent('Service unavailable.');
  });
});
