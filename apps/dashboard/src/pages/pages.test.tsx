import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import OverviewPage from './Overview';
import ReviewsPage from './Reviews';
import RepositoriesPage from './Repositories';
import HotspotsPage from './Hotspots';
import EvaluationsPage from './Evaluations';
import ReviewDetailPage from './ReviewDetail';
import EvaluationDetailPage from './EvaluationDetail';
import { dashboardApi } from '../lib/api';
import { renderWithProviders } from '../test/renderWithProviders';
import type {
  EvaluationRun, HotspotResponse, Overview, PRReview, Repository,
  ReviewDetail, ReviewListResponse,
} from '../types';

vi.mock('../lib/api', () => ({
  dashboardApi: {
    overview: vi.fn(),
    reviews: vi.fn(),
    reviewDetail: vi.fn(),
    repositories: vi.fn(),
    hotspots: vi.fn(),
    evaluations: vi.fn(),
    evaluationDetail: vi.fn(),
  },
}));

const mockApi = vi.mocked(dashboardApi);

const emptyOverview: Overview = {
  generated_at: '2026-12-07T00:00:00Z',
  metrics: {
    total_reviews: 0, successful_reviews: 0, failed_reviews: 0,
    repositories: 0, indexed_files: 0, total_findings: 0,
    critical_findings: 0, high_findings: 0,
  },
  findings_by_severity: [],
  findings_by_category: [],
  activity_over_time: [],
  recent_activity: [],
};

const review: PRReview = {
  id: 7,
  repository: 'owner/repo',
  pr_number: 12,
  pr_title: 'Harden account lookup',
  author: 'dev-user',
  head_sha: 'a'.repeat(40),
  trigger_source: 'webhook',
  status: 'processed',
  started_at: '2026-12-07T00:00:00Z',
  finished_at: '2026-12-07T00:01:00Z',
  files_reviewed: 3,
  comments_posted: 1,
  findings_count: 1,
};

const reviewDetail: ReviewDetail = {
  ...review,
  base_ref: 'main',
  head_ref: 'feature/security',
  summary: 'Reviewed changed code and accepted one security finding.',
  findings: [{
    id: 11,
    category: 'security',
    rule_id: 'SQL_INJECTION',
    title: 'Potential SQL injection',
    severity: 'high',
    confidence: 0.94,
    file_path: 'app/db.py',
    line_number: 24,
    evidence: 'cursor.execute(query)',
    description: 'The query is built from user-controlled input.',
    comment_published: true,
    github_comment_url: 'https://github.com/owner/repo/pull/12#discussion_r1',
    created_at: '2026-12-07T00:01:00Z',
  }],
};

const reviewList = (items: PRReview[]): ReviewListResponse => ({
  items, count: items.length, limit: 20, offset: 0,
});

const repository: Repository = {
  id: 3,
  full_name: 'owner/repo',
  default_branch: 'main',
  last_indexed_sha: 'a'.repeat(40),
  indexed_file_count: 14,
  chunk_count: 30,
  symbol_count: 21,
  import_count: 12,
  reference_count: 44,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-07T00:00:00Z',
};

const hotspots: HotspotResponse = {
  available: true,
  items: [{
    repository: 'owner/repo',
    file_path: 'src/auth.py',
    findings_count: 3,
    weighted_score: 11,
    critical_count: 1,
    high_count: 2,
    medium_count: 0,
    low_count: 0,
    security_count: 3,
    quality_count: 0,
    latest_finding_at: '2026-12-07T00:00:00Z',
  }],
  count: 1,
  limit: 100,
  offset: 0,
  message: 'critical=5, high=3, medium=2, low=1',
};

const evaluation: EvaluationRun = {
  run_id: '20261207T000000Z_test',
  split: 'dev',
  created_at: '2026-12-07T00:00:00Z',
  models: [{
    model_id: 'test-model', display_name: 'Test Model', provider: 'mock', variant: null,
    case_count: 10, tp: 8, fp: 1, fn: 2, precision: 0.89, recall: 0.8, f1: 0.842,
    f1_ci_95_low: 0.7, f1_ci_95_high: 0.9, file_localization_accuracy: 1,
    line_localization_accuracy: 1, judge_mean_explanation_quality: 4,
    case_failure_rate: 0, failed_or_partial_cases: 0, expected_findings: 10,
    predicted_findings: 9, clean_case_accuracy: 1, is_valid: true,
  }],
  ablations: [],
  case_failure_rate: 0,
  failed_or_partial_cases: 0,
  expected_findings: 10,
  predicted_findings: 9,
  clean_case_accuracy: 1,
  is_valid: true,
  judge_mean_explanation_quality: 4,
  judge_error_count: 0,
};

const evaluationList = (items: EvaluationRun[]) => ({
  available: true, items, count: items.length, limit: 10, offset: 0,
});
const hotspotList = (items: HotspotResponse['items']): HotspotResponse => ({
  ...hotspots, items, count: items.length,
});

beforeEach(() => vi.resetAllMocks());

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

describe('Overview page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<Overview>();
    mockApi.overview.mockReturnValue(pending.promise);
    renderWithProviders(<OverviewPage />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading workspace activity/i);
    pending.reject(new Error('Overview unavailable'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Overview unavailable');
  });
  it('shows honest empty activity and findings states', async () => {
    mockApi.overview.mockResolvedValue(emptyOverview);
    renderWithProviders(<OverviewPage />);
    expect(await screen.findByText('No persisted reviews yet')).toBeInTheDocument();
    expect(screen.getByText('No accepted findings have been persisted yet.')).toBeInTheDocument();
  });
  it('shows real review and finding metrics', async () => {
    mockApi.overview.mockResolvedValue({
      ...emptyOverview,
      metrics: { ...emptyOverview.metrics, total_reviews: 5, total_findings: 7, critical_findings: 2 },
    });
    renderWithProviders(<OverviewPage />);
    expect(await screen.findByText('5')).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
  });
});

describe('Reviews page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<ReviewListResponse>();
    mockApi.reviews.mockReturnValue(pending.promise);
    renderWithProviders(<ReviewsPage />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading persisted review history/i);
    pending.reject(new Error('Review API failed'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Review API failed');
  });
  it('shows empty state', async () => {
    mockApi.reviews.mockResolvedValue(reviewList([]));
    renderWithProviders(<ReviewsPage />);
    expect(await screen.findByText('No persisted reviews yet')).toBeInTheDocument();
  });
  it('shows real review rows and detail link', async () => {
    mockApi.reviews.mockResolvedValue(reviewList([review]));
    renderWithProviders(<ReviewsPage />);
    expect(await screen.findByText('owner/repo')).toBeInTheDocument();
    expect(screen.getByText('Harden account lookup')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'View review' })).toHaveAttribute('href', '/reviews/7');
  });
});

describe('Review detail page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<ReviewDetail>();
    mockApi.reviewDetail.mockReturnValue(pending.promise);
    renderWithProviders(<ReviewDetailPage />, ['/reviews/7']);
    expect(screen.getByRole('status')).toHaveTextContent(/loading persisted review/i);
    pending.reject(new Error('Review detail unavailable'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Review detail unavailable');
  });
  it('shows a real accepted finding and GitHub link', async () => {
    mockApi.reviewDetail.mockResolvedValue(reviewDetail);
    renderWithProviders(<ReviewDetailPage />, ['/reviews/7']);
    expect(await screen.findByText('Potential SQL injection')).toBeInTheDocument();
    expect(screen.getByText('app/db.py')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /open github comment/i })).toHaveAttribute(
      'href', reviewDetail.findings[0].github_comment_url,
    );
  });
  it('shows an empty finding state for clean reviews', async () => {
    mockApi.reviewDetail.mockResolvedValue({ ...reviewDetail, findings: [] });
    renderWithProviders(<ReviewDetailPage />, ['/reviews/7']);
    expect(await screen.findByText('No accepted findings')).toBeInTheDocument();
  });
});

describe('Repositories page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<{ items: Repository[]; count: number }>();
    mockApi.repositories.mockReturnValue(pending.promise);
    renderWithProviders(<RepositoriesPage />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading repository index metrics/i);
    pending.reject(new Error('Repository API failed'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Repository API failed');
  });
  it('shows empty state', async () => {
    mockApi.repositories.mockResolvedValue({ items: [], count: 0 });
    renderWithProviders(<RepositoriesPage />);
    expect(await screen.findByText('No repositories indexed')).toBeInTheDocument();
  });
  it('shows file, chunk, symbol, import and reference counts', async () => {
    mockApi.repositories.mockResolvedValue({ items: [repository], count: 1 });
    renderWithProviders(<RepositoriesPage />);
    expect(await screen.findByText('owner/repo')).toBeInTheDocument();
    expect(screen.getByText('30')).toBeInTheDocument();
    expect(screen.getByText('21')).toBeInTheDocument();
    expect(screen.getByText('44')).toBeInTheDocument();
  });
});

describe('Hotspots page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<HotspotResponse>();
    mockApi.hotspots.mockReturnValue(pending.promise);
    renderWithProviders(<HotspotsPage />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading persisted file hotspots/i);
    pending.reject(new Error('Hotspot API failed'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Hotspot API failed');
  });
  it('shows a real empty state', async () => {
    mockApi.hotspots.mockResolvedValue(hotspotList([]));
    renderWithProviders(<HotspotsPage />);
    expect(await screen.findByText('No hotspot findings yet')).toBeInTheDocument();
  });
  it('shows weighted hotspot ranking and severity', async () => {
    mockApi.hotspots.mockResolvedValue(hotspots);
    renderWithProviders(<HotspotsPage />);
    expect(await screen.findByText('src/auth.py')).toBeInTheDocument();
    expect(screen.getByText('11')).toBeInTheDocument();
    expect(screen.getByText('critical=5, high=3, medium=2, low=1')).toBeInTheDocument();
  });
});

describe('Evaluations page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<ReturnType<typeof evaluationList>>();
    mockApi.evaluations.mockReturnValue(pending.promise);
    renderWithProviders(<EvaluationsPage />);
    expect(screen.getByRole('status')).toHaveTextContent(/loading benchmark reports/i);
    pending.reject(new Error('Evaluation API failed'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Evaluation API failed');
  });
  it('shows empty state', async () => {
    mockApi.evaluations.mockResolvedValue(evaluationList([]));
    renderWithProviders(<EvaluationsPage />);
    expect(await screen.findByText('No benchmark summaries found')).toBeInTheDocument();
  });
  it('shows model data and benchmark detail link', async () => {
    mockApi.evaluations.mockResolvedValue(evaluationList([evaluation]));
    renderWithProviders(<EvaluationsPage />);
    expect(await screen.findByText('Test Model')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: evaluation.run_id })).toHaveAttribute(
      'href', `/evaluations/${encodeURIComponent(evaluation.run_id)}`,
    );
  });
});

describe('Evaluation detail page', () => {
  it('shows loading and error states', async () => {
    const pending = deferred<EvaluationRun>();
    mockApi.evaluationDetail.mockReturnValue(pending.promise);
    renderWithProviders(<EvaluationDetailPage />, [`/evaluations/${evaluation.run_id}`]);
    expect(screen.getByRole('status')).toHaveTextContent(/loading benchmark run/i);
    pending.reject(new Error('Evaluation detail failed'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Evaluation detail failed');
  });
  it('shows persisted benchmark detail', async () => {
    mockApi.evaluationDetail.mockResolvedValue(evaluation);
    renderWithProviders(<EvaluationDetailPage />, [`/evaluations/${evaluation.run_id}`]);
    expect(await screen.findByText('Test Model')).toBeInTheDocument();
  });
});
