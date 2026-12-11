import {
  Activity, AlertTriangle, CircleCheck, FileCode2, GitPullRequest, ShieldAlert,
} from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts';
import PageHeader from '../components/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import StatCard from '../components/StatCard';
import StatusPill from '../components/StatusPill';
import { dashboardApi } from '../lib/api';

function formatDate(value: string | null) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
}

export default function OverviewPage() {
  const overviewQuery = useQuery({
    queryKey: ['dashboard', 'overview'],
    queryFn: dashboardApi.overview,
  });

  return (
    <>
      <PageHeader
        eyebrow="COMMAND CENTER"
        title="Engineering overview"
        description="A live view of persisted pull-request reviews, accepted findings and repository intelligence."
        action={(
          <button className="button-secondary" onClick={() => void overviewQuery.refetch()} type="button">
            Refresh
          </button>
        )}
      />
      {overviewQuery.isLoading ? <LoadingState message="Loading workspace activity…" /> : null}
      {overviewQuery.isError ? (
        <ErrorState
          message={overviewQuery.error instanceof Error ? overviewQuery.error.message : 'Could not load overview.'}
          onRetry={() => void overviewQuery.refetch()}
        />
      ) : null}

      {overviewQuery.data ? (
        <>
          <div className="stat-grid">
            <StatCard label="Pull request reviews" value={overviewQuery.data.metrics.total_reviews} detail={`${overviewQuery.data.metrics.successful_reviews} processed successfully`} icon={<GitPullRequest size={19} />} tone="violet" />
            <StatCard label="Accepted findings" value={overviewQuery.data.metrics.total_findings} detail="Persisted after review validation" icon={<Activity size={19} />} tone="blue" />
            <StatCard label="Critical findings" value={overviewQuery.data.metrics.critical_findings} detail="Highest-severity accepted findings" icon={<ShieldAlert size={19} />} tone="amber" />
            <StatCard label="High findings" value={overviewQuery.data.metrics.high_findings} detail={`${overviewQuery.data.metrics.repositories} repositories · ${overviewQuery.data.metrics.indexed_files.toLocaleString()} indexed files`} icon={<AlertTriangle size={19} />} tone="mint" />
          </div>

          <div className="overview-chart-grid">
            <section className="panel chart-panel">
              <div className="panel-heading">
                <div><div className="eyebrow">FINDING DISTRIBUTION</div><h2>Findings by severity</h2></div>
                <span className="panel-icon"><ShieldAlert size={18} /></span>
              </div>
              {overviewQuery.data.findings_by_severity.length ? (
                <div className="chart-area">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={overviewQuery.data.findings_by_severity} margin={{ top: 8, right: 10, left: -18, bottom: 4 }}>
                      <CartesianGrid stroke="#26334d" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="severity" tick={{ fill: '#8291aa', fontSize: 10 }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fill: '#8291aa', fontSize: 10 }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ background: '#111a2e', border: '1px solid #26334d', borderRadius: 10, color: '#e5eaf5' }} />
                      <Bar dataKey="count" name="Findings" fill="#998aff" radius={[5, 5, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <div className="chart-empty">No accepted findings have been persisted yet.</div>}
            </section>

            <section className="panel chart-panel">
              <div className="panel-heading">
                <div><div className="eyebrow">FINDING CLASSIFICATION</div><h2>Findings by category</h2></div>
                <span className="panel-icon"><FileCode2 size={18} /></span>
              </div>
              {overviewQuery.data.findings_by_category.length ? (
                <div className="chart-area">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={overviewQuery.data.findings_by_category} margin={{ top: 8, right: 10, left: -18, bottom: 4 }}>
                      <CartesianGrid stroke="#26334d" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="category" tick={{ fill: '#8291aa', fontSize: 10 }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fill: '#8291aa', fontSize: 10 }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ background: '#111a2e', border: '1px solid #26334d', borderRadius: 10, color: '#e5eaf5' }} />
                      <Bar dataKey="count" name="Findings" fill="#66c9b5" radius={[5, 5, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <div className="chart-empty">Category totals will appear when reviews produce accepted findings.</div>}
            </section>
          </div>

          <section className="panel chart-panel">
            <div className="panel-heading">
              <div><div className="eyebrow">REVIEW ACTIVITY</div><h2>Reviews over the last 14 days</h2></div>
              <span className="panel-icon"><Activity size={18} /></span>
            </div>
            <div className="chart-area">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={overviewQuery.data.activity_over_time} margin={{ top: 10, right: 16, left: -18, bottom: 4 }}>
                  <CartesianGrid stroke="#26334d" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" tick={{ fill: '#8291aa', fontSize: 9 }} axisLine={false} tickLine={false} tickFormatter={(value) => value.slice(5)} />
                  <YAxis allowDecimals={false} tick={{ fill: '#8291aa', fontSize: 10 }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={{ background: '#111a2e', border: '1px solid #26334d', borderRadius: 10, color: '#e5eaf5' }} labelFormatter={(value) => `Date: ${value}`} />
                  <Line type="monotone" dataKey="reviews" name="Reviews" stroke="#998aff" strokeWidth={2.5} dot={{ r: 3, fill: '#998aff', strokeWidth: 0 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          <div className="content-grid overview-grid">
            <section className="panel activity-panel">
              <div className="panel-heading">
                <div><div className="eyebrow">LATEST REVIEWS</div><h2>Recent pull-request activity</h2></div>
                <span className="panel-icon"><GitPullRequest size={18} /></span>
              </div>
              {overviewQuery.data.recent_activity.length ? (
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>Repository</th><th>Pull request</th><th>Author</th><th>Findings</th><th>Status</th><th>Started</th></tr></thead>
                    <tbody>
                      {overviewQuery.data.recent_activity.map((review) => (
                        <tr key={review.id}>
                          <td className="primary-cell">{review.repository}</td>
                          <td>#{review.pr_number}</td>
                          <td>{review.author ?? '—'}</td>
                          <td>{review.findings_count}</td>
                          <td><StatusPill status={review.status} /></td>
                          <td>{formatDate(review.started_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState icon={<GitPullRequest size={25} />} title="No persisted reviews yet" description="A completed pull-request review will appear after the review pipeline saves its accepted results." />
              )}
            </section>

            <section className="panel snapshot-panel">
              <div className="panel-heading"><div><div className="eyebrow">WORKSPACE SNAPSHOT</div><h2>System at a glance</h2></div></div>
              <div className="snapshot-row"><div className="snapshot-icon violet-bg"><GitPullRequest size={17} /></div><div><strong>{overviewQuery.data.metrics.total_reviews} review runs</strong><span>Persisted pull-request reviews</span></div></div>
              <div className="snapshot-row"><div className="snapshot-icon mint-bg"><CircleCheck size={17} /></div><div><strong>{overviewQuery.data.metrics.successful_reviews} completed</strong><span>{overviewQuery.data.metrics.failed_reviews} failed review runs</span></div></div>
              <div className="snapshot-row"><div className="snapshot-icon amber-bg"><ShieldAlert size={17} /></div><div><strong>{overviewQuery.data.metrics.total_findings} accepted findings</strong><span>{overviewQuery.data.metrics.critical_findings} critical · {overviewQuery.data.metrics.high_findings} high</span></div></div>
              <div className="snapshot-row"><div className="snapshot-icon violet-bg"><FileCode2 size={17} /></div><div><strong>{overviewQuery.data.metrics.indexed_files.toLocaleString()} source files</strong><span>Across {overviewQuery.data.metrics.repositories} indexed repositories</span></div></div>
            </section>
          </div>
        </>
      ) : null}
    </>
  );
}
