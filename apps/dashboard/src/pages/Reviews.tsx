import { useMemo, useState } from 'react';
import { GitPullRequest, Search } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import PageHeader from '../components/PageHeader';
import StatusPill from '../components/StatusPill';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import { dashboardApi } from '../lib/api';

const PAGE_SIZE = 20;

export default function ReviewsPage() {
  const [search, setSearch] = useState('');
  const [repository, setRepository] = useState('');
  const [status, setStatus] = useState('');
  const [severity, setSeverity] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [offset, setOffset] = useState(0);

  const filters = {
    q: search.trim() || undefined,
    repository: repository.trim() || undefined,
    status: status || undefined,
    severity: severity || undefined,
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const reviewsQuery = useQuery({
    queryKey: ['dashboard', 'reviews', filters],
    queryFn: () => dashboardApi.reviews(filters),
  });
  const repositoryOptions = useMemo(
    () => [...new Set(reviewsQuery.data?.items.map((item) => item.repository) ?? [])].sort(),
    [reviewsQuery.data?.items],
  );
  const count = reviewsQuery.data?.count ?? 0;
  const pageCount = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const page = Math.floor(offset / PAGE_SIZE) + 1;

  const resetPage = () => setOffset(0);

  return (
    <>
      <PageHeader
        eyebrow="REVIEW HISTORY"
        title="Pull request reviews"
        description="Search persisted review runs, inspect accepted findings and open the related GitHub comments."
        action={<button className="button-secondary" onClick={() => void reviewsQuery.refetch()} type="button">Refresh</button>}
      />
      <section className="panel review-filters" aria-label="Review filters">
        <label className="search-box">
          <Search size={16} />
          <input value={search} onChange={(event) => { setSearch(event.target.value); resetPage(); }} placeholder="Search repository, PR, title or author" aria-label="Search reviews" />
        </label>
        <label>
          Repository
          <input className="filter-input" list="review-repositories" value={repository} onChange={(event) => { setRepository(event.target.value); resetPage(); }} placeholder="All repositories" />
          <datalist id="review-repositories">
            {repositoryOptions.map((item) => <option key={item} value={item} />)}
          </datalist>
        </label>
        <label>
          Status
          <select className="filter-select" value={status} onChange={(event) => { setStatus(event.target.value); resetPage(); }}>
            <option value="">All statuses</option>
            <option value="processed">Processed</option>
            <option value="failed">Failed</option>
            <option value="processing">Processing</option>
            <option value="partial">Partial</option>
          </select>
        </label>
        <label>
          Severity
          <select className="filter-select" value={severity} onChange={(event) => { setSeverity(event.target.value); resetPage(); }}>
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </label>
        <label>
          From
          <input className="filter-input" type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); resetPage(); }} />
        </label>
        <label>
          To
          <input className="filter-input" type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); resetPage(); }} />
        </label>
      </section>

      {reviewsQuery.isLoading ? <LoadingState message="Loading persisted review history…" /> : null}
      {reviewsQuery.isError ? (
        <ErrorState
          message={reviewsQuery.error instanceof Error ? reviewsQuery.error.message : 'Could not load reviews.'}
          onRetry={() => void reviewsQuery.refetch()}
        />
      ) : null}

      {reviewsQuery.data ? (
        <section className="panel">
          <div className="list-toolbar">
            <div><div className="eyebrow">PERSISTED REVIEWS</div><h2>Review runs <span className="count-badge">{count}</span></h2></div>
            <span className="muted-cell">Page {page} of {pageCount}</span>
          </div>
          {reviewsQuery.data.items.length ? (
            <>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Repository</th><th>Pull request</th><th>Author</th><th>Files</th><th>Findings</th><th>Comments</th><th>Status</th><th>Started</th><th>Details</th></tr></thead>
                  <tbody>
                    {reviewsQuery.data.items.map((item) => (
                      <tr key={item.id}>
                        <td className="primary-cell">{item.repository}</td>
                        <td>#{item.pr_number}<div className="muted-cell">{item.pr_title ?? 'Untitled pull request'}</div></td>
                        <td>{item.author ?? '—'}</td>
                        <td>{item.files_reviewed}</td>
                        <td>{item.findings_count}</td>
                        <td>{item.comments_posted}</td>
                        <td><StatusPill status={item.status} /></td>
                        <td>{item.started_at ? new Date(item.started_at).toLocaleString() : '—'}</td>
                        <td><Link className="table-link" to={`/reviews/${item.id}`}>View review</Link></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="evaluation-pagination">
                <span>Showing {offset + 1}–{Math.min(offset + PAGE_SIZE, count)} of {count} review runs</span>
                <div>
                  <button className="button-secondary" type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
                  <button className="button-secondary" type="button" disabled={offset + PAGE_SIZE >= count} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button>
                </div>
              </div>
            </>
          ) : (
            <EmptyState
              icon={<GitPullRequest size={25} />}
              title={count ? 'No reviews on this page' : 'No persisted reviews yet'}
              description={count ? 'Move to another page or adjust your filters.' : 'A completed pull-request review will appear here after the review pipeline saves its accepted results.'}
            />
          )}
        </section>
      ) : null}
      <p className="data-footnote">Only completed review runs and their accepted findings are shown here. Webhook delivery audit records remain separate from this review history.</p>
    </>
  );
}
