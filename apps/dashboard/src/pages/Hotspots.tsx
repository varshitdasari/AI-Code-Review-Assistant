import { useState } from 'react';
import { AlertTriangle, FileWarning } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import PageHeader from '../components/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import { dashboardApi } from '../lib/api';

function SeverityPill({ severity }: { severity: string }) {
  return <span className={`severity-pill severity-${severity}`}>{severity}</span>;
}

export default function HotspotsPage() {
  const [repository, setRepository] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const hotspotsQuery = useQuery({
    queryKey: ['dashboard', 'hotspots', { repository, dateFrom, dateTo }],
    queryFn: () => dashboardApi.hotspots({
      repository: repository || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      limit: 100,
      offset: 0,
    }),
  });

  return (
    <>
      <PageHeader
        eyebrow="CODE QUALITY SIGNALS"
        title="File hotspots"
        description="Find files with repeated accepted findings, ranked by severity rather than file size or change frequency."
        action={<button className="button-secondary" onClick={() => void hotspotsQuery.refetch()} type="button">Refresh</button>}
      />
      <section className="panel review-filters" aria-label="Hotspot filters">
        <label>
          Repository
          <input className="filter-input" value={repository} onChange={(event) => setRepository(event.target.value)} placeholder="All repositories" />
        </label>
        <label>
          From
          <input className="filter-input" type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
        </label>
        <label>
          To
          <input className="filter-input" type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
        </label>
      </section>

      {hotspotsQuery.isLoading ? <LoadingState message="Loading persisted file hotspots…" /> : null}
      {hotspotsQuery.isError ? (
        <ErrorState
          message={hotspotsQuery.error instanceof Error ? hotspotsQuery.error.message : 'Could not load hotspot data.'}
          onRetry={() => void hotspotsQuery.refetch()}
        />
      ) : null}
      {hotspotsQuery.data && hotspotsQuery.data.items.length === 0 ? (
        <EmptyState
          icon={<FileWarning size={25} />}
          title="No hotspot findings yet"
          description="No accepted findings match the selected repositories and date range. This is a genuine empty result, not missing analytics."
        />
      ) : null}
      {hotspotsQuery.data && hotspotsQuery.data.items.length > 0 ? (
        <section className="panel">
          <div className="panel-heading">
            <div><div className="eyebrow">RANKED FILES</div><h2>{hotspotsQuery.data.count} file hotspots</h2></div>
            <span className="panel-icon"><AlertTriangle size={18} /></span>
          </div>
          <p className="chart-note">{hotspotsQuery.data.message}</p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Rank</th><th>Repository / file</th><th>Weighted score</th><th>Findings</th><th>Severity</th><th>Category</th><th>Latest finding</th></tr>
              </thead>
              <tbody>
                {hotspotsQuery.data.items.map((item, index) => (
                  <tr key={`${item.repository}:${item.file_path}`}>
                    <td className="mono-cell">#{index + 1}</td>
                    <td className="hotspot-file">
                      <strong>{item.file_path}</strong>
                      <span>{item.repository}</span>
                    </td>
                    <td className="f1-cell">{item.weighted_score}</td>
                    <td>{item.findings_count}</td>
                    <td className="severity-counts">
                      {item.critical_count ? <SeverityPill severity="critical" /> : null}
                      {item.high_count ? <SeverityPill severity="high" /> : null}
                      {item.medium_count ? <SeverityPill severity="medium" /> : null}
                      {item.low_count ? <SeverityPill severity="low" /> : null}
                    </td>
                    <td>{item.security_count} security · {item.quality_count} quality</td>
                    <td>{item.latest_finding_at ? new Date(item.latest_finding_at).toLocaleDateString() : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="data-footnote">A file receives 5 points per critical, 3 per high, 2 per medium and 1 per low finding. The table sorts by weighted score, then by latest finding timestamp. It does not use file size or change frequency as a risk signal.</p>
        </section>
      ) : null}
    </>
  );
}
