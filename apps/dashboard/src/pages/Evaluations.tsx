import { useMemo, useState } from 'react';
import { Activity, BarChart3 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '../components/QueryStates';
import { dashboardApi } from '../lib/api';
import type { EvaluationModel, EvaluationRun } from '../types';

const PAGE_SIZE = 10;
const LINE_COLORS = ['#9a8cff', '#66c9b5', '#e5b86c', '#73a9ed', '#ed8ba2', '#b2c778'];

const formatPercent = (value: number | null) => (
  value == null ? '—' : `${(value * 100).toFixed(1)}%`
);

function formatConfidenceInterval(model: EvaluationModel) {
  if (model.f1_ci_95_low == null || model.f1_ci_95_high == null) return '—';
  return `${formatPercent(model.f1_ci_95_low)} – ${formatPercent(model.f1_ci_95_high)}`;
}

function shortRunLabel(run: EvaluationRun) {
  return run.run_id.length > 16 ? run.run_id.slice(8, 16) : run.run_id;
}

function SplitTrend({
  split,
  runs,
  includeInvalid,
}: {
  split: 'dev' | 'holdout';
  runs: EvaluationRun[];
  includeInvalid: boolean;
}) {
  const splitRuns = runs.filter((run) => run.split === split);
  const visibleRuns = includeInvalid
    ? splitRuns
    : splitRuns.filter((run) => run.is_valid);
  const modelSeries = useMemo(() => {
    const seen = new Map<string, string>();
    for (const run of visibleRuns) {
      for (const model of run.models) {
        const key = model.model_id ?? model.display_name ?? 'unknown-model';
        if (!seen.has(key)) seen.set(key, model.display_name ?? key);
      }
    }
    return [...seen.entries()].map(([key, label], index) => ({
      key: `series_${index}`,
      modelId: key,
      label,
      color: LINE_COLORS[index % LINE_COLORS.length],
    }));
  }, [visibleRuns]);

  const chartData = [...visibleRuns].reverse().map((run) => {
    const row: Record<string, string | number | null> = { run: shortRunLabel(run) };
    for (const [index, series] of modelSeries.entries()) {
      const model = run.models.find((item) => (
        (item.model_id ?? item.display_name ?? 'unknown-model') === series.modelId
      ));
      row[series.key] = model?.f1 == null ? null : Number((model.f1 * 100).toFixed(1));
      row[`${series.key}_model`] = series.label;
      row[`${series.key}_index`] = index;
    }
    return row;
  });

  return (
    <section className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">{split.toUpperCase()} SPLIT</div>
          <h2>{split === 'dev' ? 'Development trend' : 'Holdout trend'}</h2>
        </div>
        <span className="panel-icon"><BarChart3 size={18} /></span>
      </div>
      <div className="chart-note">
        {includeInvalid
          ? 'Includes valid and invalid runs. Invalid results are visibly marked in the history table.'
          : 'Invalid runs are excluded. Only runs with a case failure rate of 10% or less are plotted.'}
      </div>
      {visibleRuns.length === 0 ? (
        <div className="chart-empty">
          {splitRuns.length === 0
            ? `No ${split} benchmark reports are available yet.`
            : 'All runs in this split are invalid. Enable “Include invalid runs” to inspect them.'}
        </div>
      ) : (
        <div className="chart-area">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 12, right: 18, left: -18, bottom: 4 }}>
              <CartesianGrid stroke="#26334d" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="run" tick={{ fill: '#8291aa', fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis domain={[0, 100]} tick={{ fill: '#8291aa', fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(value) => `${value}%`} />
              <Tooltip
                contentStyle={{ background: '#111a2e', border: '1px solid #26334d', borderRadius: 12, color: '#e5eaf5' }}
                formatter={(value, name) => [`${value ?? '—'}%`, String(name)]}
                labelFormatter={(label) => `Run ${label}`}
              />
              {modelSeries.map((series) => (
                <Line
                  key={series.key}
                  type="monotone"
                  dataKey={series.key}
                  name={series.label}
                  stroke={series.color}
                  strokeWidth={2.5}
                  dot={{ r: 4, fill: series.color, strokeWidth: 0 }}
                  connectNulls
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}

function ValidityPill({ isValid }: { isValid: boolean }) {
  return (
    <span className={`status-pill ${isValid ? 'status-success' : 'status-danger'}`}>
      <span />{isValid ? 'Valid' : 'Invalid'}
    </span>
  );
}

export default function EvaluationsPage() {
  const [splitFilter, setSplitFilter] = useState<'all' | 'dev' | 'holdout'>('all');
  const [modelFilter, setModelFilter] = useState('');
  const [includeInvalid, setIncludeInvalid] = useState(false);
  const [offset, setOffset] = useState(0);

  const filters = {
    split: splitFilter === 'all' ? undefined : splitFilter,
    modelId: modelFilter || undefined,
    limit: PAGE_SIZE,
    offset,
  };
  const evaluationsQuery = useQuery({
    queryKey: ['dashboard', 'evaluations', filters],
    queryFn: () => dashboardApi.evaluations(filters),
  });
  const items = evaluationsQuery.data?.items ?? [];
  const modelOptions = Array.from(new Set(
    items.flatMap((run) => run.models.map((model) => model.model_id).filter(
      (modelId): modelId is string => Boolean(modelId),
    )),
  )).sort();
  const latestRun = items[0];
  const pageCount = Math.max(1, Math.ceil((evaluationsQuery.data?.count ?? 0) / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <>
      <PageHeader
        eyebrow="BENCHMARK INTELLIGENCE"
        title="Evaluation trends"
        description="Review Phase 4 benchmark results, report validity and model-level quality metrics."
        action={(
          <button className="button-secondary" onClick={() => void evaluationsQuery.refetch()} type="button">
            Refresh
          </button>
        )}
      />

      <section className="panel eval-controls" aria-label="Evaluation filters">
        <label>
          Split
          <select
            className="filter-select"
            value={splitFilter}
            onChange={(event) => {
              setSplitFilter(event.target.value as 'all' | 'dev' | 'holdout');
              setOffset(0);
            }}
          >
            <option value="all">All splits</option>
            <option value="dev">Development</option>
            <option value="holdout">Holdout</option>
          </select>
        </label>
        <label>
          Model
          <select
            className="filter-select"
            value={modelFilter}
            onChange={(event) => {
              setModelFilter(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">All models</option>
            {modelOptions.map((modelId) => <option key={modelId} value={modelId}>{modelId}</option>)}
          </select>
        </label>
        <label className="validity-toggle">
          <input
            type="checkbox"
            checked={includeInvalid}
            onChange={(event) => setIncludeInvalid(event.target.checked)}
          />
          Include invalid runs in trends
        </label>
      </section>

      {evaluationsQuery.isLoading ? <LoadingState message="Loading benchmark reports…" /> : null}
      {evaluationsQuery.isError ? (
        <ErrorState
          message={evaluationsQuery.error instanceof Error ? evaluationsQuery.error.message : 'Could not load evaluation reports.'}
          onRetry={() => void evaluationsQuery.refetch()}
        />
      ) : null}
      {evaluationsQuery.data && items.length === 0 ? (
        <EmptyState
          icon={<BarChart3 size={25} />}
          title="No benchmark summaries found"
          description={evaluationsQuery.data.message || 'No reports match the selected split and model filters.'}
        />
      ) : null}

      {items.length > 0 ? (
        <>
          {(splitFilter === 'all' || splitFilter === 'dev') && (
            <SplitTrend split="dev" runs={items} includeInvalid={includeInvalid} />
          )}
          {(splitFilter === 'all' || splitFilter === 'holdout') && (
            <SplitTrend split="holdout" runs={items} includeInvalid={includeInvalid} />
          )}

          <section className="panel evaluation-table">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">SAVED REPORTS</div>
                <h2>Benchmark run history</h2>
              </div>
              <span className="panel-icon"><Activity size={18} /></span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Run</th><th>Split</th><th>Validity</th><th>Model</th><th>Cases</th>
                    <th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th>
                    <th>F1</th><th>F1 95% CI</th><th>Line loc.</th><th>Judge</th>
                    <th>Failure rate</th><th>Clean accuracy</th>
                  </tr>
                </thead>
                <tbody>
                  {items.flatMap((run) => run.models.map((model, index) => (
                    <tr key={`${run.run_id}-${model.model_id ?? index}`}>
                      <td className="mono-cell">
                        <Link className="table-link" to={`/evaluations/${encodeURIComponent(run.run_id)}`}>
                          {run.run_id}
                        </Link>
                      </td>
                      <td><span className="split-badge">{run.split ?? '—'}</span></td>
                      <td><ValidityPill isValid={run.is_valid && model.is_valid} /></td>
                      <td className="primary-cell">{model.display_name ?? model.model_id ?? '—'}</td>
                      <td>{model.case_count ?? '—'}</td><td>{model.tp ?? '—'}</td><td>{model.fp ?? '—'}</td><td>{model.fn ?? '—'}</td>
                      <td>{formatPercent(model.precision)}</td><td>{formatPercent(model.recall)}</td>
                      <td className="f1-cell">{formatPercent(model.f1)}</td>
                      <td>{formatConfidenceInterval(model)}</td>
                      <td>{formatPercent(model.line_localization_accuracy)}</td>
                      <td>{model.judge_mean_explanation_quality == null ? 'n/a' : `${model.judge_mean_explanation_quality.toFixed(2)} / 5`}</td>
                      <td>{formatPercent(model.case_failure_rate)}</td>
                      <td>{formatPercent(model.clean_case_accuracy)}</td>
                    </tr>
                  ))) }
                </tbody>
              </table>
            </div>
            <div className="evaluation-pagination">
              <span>{evaluationsQuery.data?.count ?? 0} matching runs · Page {currentPage} of {pageCount}</span>
              <div>
                <button
                  className="button-secondary"
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                >Previous</button>
                <button
                  className="button-secondary"
                  type="button"
                  disabled={offset + PAGE_SIZE >= (evaluationsQuery.data?.count ?? 0)}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >Next</button>
              </div>
            </div>
          </section>

          {latestRun?.ablations.length ? (
            <section className="panel evaluation-table">
              <div className="panel-heading">
                <div><div className="eyebrow">LATEST ABLATION</div><h2>Critic and RAG configurations</h2></div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Variant</th><th>Critic</th><th>RAG</th><th>TP</th><th>FP</th><th>FN</th><th>F1</th><th>Failure rate</th><th>Validity</th></tr></thead>
                  <tbody>
                    {latestRun.ablations.map((row, index) => (
                      <tr key={`${row.variant ?? 'variant'}-${index}`}>
                        <td className="primary-cell">{row.variant ?? '—'}</td>
                        <td>{row.critic_enabled ? 'On' : 'Off'}</td><td>{row.rag_enabled ? 'On' : 'Off'}</td>
                        <td>{row.tp ?? '—'}</td><td>{row.fp ?? '—'}</td><td>{row.fn ?? '—'}</td>
                        <td className="f1-cell">{formatPercent(row.f1)}</td>
                        <td>{formatPercent(row.case_failure_rate ?? null)}</td>
                        <td><ValidityPill isValid={Boolean(row.is_valid)} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          <p className="data-footnote">
            A run is marked invalid when any model row has a case failure rate above 10%, or when the failure-rate metric is missing. Invalid runs remain visible in history but are excluded from trend charts unless enabled. The dashboard reads saved summary.json files; it does not execute evaluations or change benchmark scores.
          </p>
        </>
      ) : null}
    </>
  );
}
