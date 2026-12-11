import { ArrowLeft, ExternalLink, GitPullRequest, ShieldAlert } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import StatusPill from '../components/StatusPill';
import { dashboardApi } from '../lib/api';

function SeverityPill({ severity }: { severity: string }) {
  return <span className={`severity-pill severity-${severity.toLowerCase()}`}>{severity}</span>;
}

function formatDate(value: string | null) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
}

export default function ReviewDetailPage() {
  const { id } = useParams<{ id: string }>();
  const reviewId = Number(id);
  const validId = Number.isInteger(reviewId) && reviewId > 0;
  const reviewQuery = useQuery({
    queryKey: ['dashboard', 'review-detail', reviewId],
    queryFn: () => dashboardApi.reviewDetail(reviewId),
    enabled: validId,
  });

  return (
    <>
      <PageHeader
        eyebrow="PULL REQUEST REVIEW"
        title={reviewQuery.data?.pr_title || 'Review details'}
        description={reviewQuery.data ? `${reviewQuery.data.repository} · Pull request #${reviewQuery.data.pr_number}` : 'Persisted review metadata and accepted findings.'}
        action={<Link className="button-secondary" to="/reviews"><ArrowLeft size={15} /> Back to reviews</Link>}
      />
      {!validId ? <EmptyState icon={<GitPullRequest size={25} />} title="Invalid review ID" description="The review identifier in this URL is not valid." /> : null}
      {validId && reviewQuery.isLoading ? <LoadingState message="Loading persisted review…" /> : null}
      {reviewQuery.isError ? (
        <ErrorState
          message={reviewQuery.error instanceof Error ? reviewQuery.error.message : 'Could not load review details.'}
          onRetry={() => void reviewQuery.refetch()}
        />
      ) : null}
      {validId && reviewQuery.data ? (
        <>
          <section className="panel detail-panel">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">REVIEW RUN · {reviewQuery.data.trigger_source.toUpperCase()}</div>
                <h2>{reviewQuery.data.repository} #{reviewQuery.data.pr_number}</h2>
              </div>
              <StatusPill status={reviewQuery.data.status} />
            </div>
            {reviewQuery.data.summary ? <p className="review-summary">{reviewQuery.data.summary}</p> : null}
            <dl className="detail-grid">
              <div><dt>Author</dt><dd>{reviewQuery.data.author ?? '—'}</dd></div>
              <div><dt>Head commit</dt><dd className="mono-cell">{reviewQuery.data.head_sha}</dd></div>
              <div><dt>Base branch</dt><dd>{reviewQuery.data.base_ref ?? '—'}</dd></div>
              <div><dt>Head branch</dt><dd>{reviewQuery.data.head_ref ?? '—'}</dd></div>
              <div><dt>Files reviewed</dt><dd>{reviewQuery.data.files_reviewed}</dd></div>
              <div><dt>Comments posted</dt><dd>{reviewQuery.data.comments_posted}</dd></div>
              <div><dt>Started</dt><dd>{formatDate(reviewQuery.data.started_at)}</dd></div>
              <div><dt>Finished</dt><dd>{formatDate(reviewQuery.data.finished_at)}</dd></div>
            </dl>
          </section>

          <section className="panel findings-panel">
            <div className="panel-heading">
              <div><div className="eyebrow">ACCEPTED FINDINGS</div><h2>{reviewQuery.data.findings.length} finding{reviewQuery.data.findings.length === 1 ? '' : 's'}</h2></div>
              <span className="panel-icon"><ShieldAlert size={18} /></span>
            </div>
            {reviewQuery.data.findings.length ? (
              <div className="finding-list">
                {reviewQuery.data.findings.map((finding) => (
                  <article className="finding-card" key={finding.id}>
                    <div className="finding-heading">
                      <div>
                        <div className="finding-meta">
                          <SeverityPill severity={finding.severity} />
                          <span className="split-badge">{finding.category}</span>
                          <span className="mono-cell">{finding.rule_id}</span>
                        </div>
                        <h3>{finding.title}</h3>
                      </div>
                      <span className="finding-confidence">{Math.round(finding.confidence * 100)}% confidence</span>
                    </div>
                    <div className="finding-location">
                      <code>{finding.file_path}</code>
                      <span>Line {finding.line_number}</span>
                    </div>
                    {finding.description ? <p className="finding-description">{finding.description}</p> : null}
                    {finding.evidence ? (
                      <div className="finding-evidence">
                        <div className="eyebrow">REDACTED EVIDENCE</div>
                        <pre>{finding.evidence}</pre>
                      </div>
                    ) : null}
                    <div className="finding-footer">
                      <span className={finding.comment_published ? 'published-state' : 'unpublished-state'}>
                        {finding.comment_published ? 'GitHub comment published' : 'No inline comment recorded'}
                      </span>
                      {finding.github_comment_url ? (
                        <a className="table-link" href={finding.github_comment_url} target="_blank" rel="noreferrer">
                          Open GitHub comment <ExternalLink size={12} />
                        </a>
                      ) : null}
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <EmptyState icon={<ShieldAlert size={25} />} title="No accepted findings" description="The review completed without any accepted security or quality findings." />
            )}
          </section>
        </>
      ) : null}
    </>
  );
}
