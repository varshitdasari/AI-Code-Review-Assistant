import { ArrowLeft, BarChart3 } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { EmptyState, ErrorState, LoadingState } from '../components/QueryStates';
import { dashboardApi } from '../lib/api';
import type { EvaluationModel } from '../types';

const formatPercent = (value: number | null) => (
  value == null ? '—' : `${(value * 100).toFixed(1)}%`
);

function formatConfidenceInterval(model: EvaluationModel) {
  if (model.f1_ci_95_low == null || model.f1_ci_95_high == null) return '—';
  return `${formatPercent(model.f1_ci_95_low)} – ${formatPercent(model.f1_ci_95_high)}`;
}

export default function EvaluationDetailPage() {
  const { runId = '' } = useParams<{ runId: string }>();
  const evaluationQuery = useQuery({
    queryKey: ['dashboard', 'evaluation-detail', runId],
    queryFn: () => dashboardApi.evaluationDetail(runId),
    enabled: Boolean(runId),
  });
  const run = evaluationQuery.data;
  const isNotFound = evaluationQuery.isError
    && evaluationQuery.error instanceof Error
    && /not found/i.test(evaluationQuery.error.message);

  return (
    <>
      <PageHeader
        eyebrow="BENCHMARK RUN"
        title="Evaluation details"
        description="Model comparison, run validity and critic/RAG ablation results for this saved benchmark run."
        action={<Link className="button-secondary" to="/evaluations"><ArrowLeft size={15} /> Back to evaluations</Link>}
      />
      {evaluationQuery.isLoading ? <LoadingState message="Loading benchmark run…" /> : null}
      {evaluationQuery.isError && !isNotFound ? (
        <ErrorState
          message={evaluationQuery.error instanceof Error ? evaluationQuery.error.message : 'Could not load benchmark run.'}
          onRetry={() => void evaluationQuery.refetch()}
        />
      ) : null}
      {isNotFound || (!evaluationQuery.isLoading && !evaluationQuery.isError && !run) ? (
        <EmptyState icon={<BarChart3 size={25} />} title="Benchmark run not found" description="This run ID is not present in the saved evaluation summaries." />
      ) : null}
      {run ? (
        <>
          <section className="panel evaluation-summary">
            <div className="panel-heading">
              <div><div className="eyebrow">RUN SUMMARY</div><h2 className="mono-cell">{run.run_id}</h2></div>
              <div className="evaluation-summary-tags">
                <span className="split-badge">{run.split ?? 'Unknown split'}</span>
                <span className={`status-pill ${run.is_valid ? 'status-success' : 'status-danger'}`}><span />{run.is_valid ? 'Valid run' : 'Invalid run'}</span>
              </div>
            </div>
            <div className="evaluation-quality-grid">
              <div><span>Case failure rate</span><strong>{formatPercent(run.case_failure_rate)}</strong></div>
              <div><span>Failed / partial cases</span><strong>{run.failed_or_partial_cases ?? '—'}</strong></div>
              <div><span>Expected findings</span><strong>{run.expected_findings ?? '—'}</strong></div>
              <div><span>Predicted findings</span><strong>{run.predicted_findings ?? '—'}</strong></div>
              <div><span>Clean-case accuracy</span><strong>{formatPercent(run.clean_case_accuracy)}</strong></div>
              <div><span>Judge score</span><strong>{run.judge_mean_explanation_quality == null ? 'n/a' : `${run.judge_mean_explanation_quality.toFixed(2)} / 5`}</strong></div>
            </div>
            {!run.is_valid ? (
              <p className="evaluation-invalid-note">
                This run is excluded from trend charts by default because at least one model result exceeded the 10% case failure threshold or did not report a failure rate.
              </p>
            ) : null}
          </section>

          <section className="panel evaluation-table">
            <div className="panel-heading"><div><div className="eyebrow">MODEL COMPARISON</div><h2>Model-level results</h2></div></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Model</th><th>Cases</th><th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th><th>F1</th><th>F1 95% CI</th><th>Line loc.</th><th>Judge</th><th>Failure rate</th><th>Validity</th></tr></thead>
                <tbody>
                  {run.models.map((model, index) => (
                    <tr key={`${model.model_id ?? 'model'}-${index}`}>
                      <td className="primary-cell">{model.display_name ?? model.model_id ?? '—'}</td>
                      <td>{model.case_count ?? '—'}</td><td>{model.tp ?? '—'}</td><td>{model.fp ?? '—'}</td><td>{model.fn ?? '—'}</td>
                      <td>{formatPercent(model.precision)}</td><td>{formatPercent(model.recall)}</td><td className="f1-cell">{formatPercent(model.f1)}</td>
                      <td>{formatConfidenceInterval(model)}</td><td>{formatPercent(model.line_localization_accuracy)}</td>
                      <td>{model.judge_mean_explanation_quality == null ? 'n/a' : `${model.judge_mean_explanation_quality.toFixed(2)} / 5`}</td>
                      <td>{formatPercent(model.case_failure_rate)}</td>
                      <td><span className={`status-pill ${model.is_valid ? 'status-success' : 'status-danger'}`}><span />{model.is_valid ? 'Valid' : 'Invalid'}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {run.ablations.length ? (
            <section className="panel evaluation-table">
              <div className="panel-heading"><div><div className="eyebrow">ABLATION RESULTS</div><h2>Critic and RAG configurations</h2></div></div>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Variant</th><th>Critic</th><th>RAG</th><th>TP</th><th>FP</th><th>FN</th><th>F1</th><th>Failure rate</th><th>Validity</th></tr></thead>
                  <tbody>
                    {run.ablations.map((row, index) => (
                      <tr key={`${row.variant ?? 'variant'}-${index}`}>
                        <td className="primary-cell">{row.variant ?? '—'}</td><td>{row.critic_enabled ? 'On' : 'Off'}</td><td>{row.rag_enabled ? 'On' : 'Off'}</td>
                        <td>{row.tp ?? '—'}</td><td>{row.fp ?? '—'}</td><td>{row.fn ?? '—'}</td><td className="f1-cell">{formatPercent(row.f1)}</td>
                        <td>{formatPercent(row.case_failure_rate ?? null)}</td>
                        <td><span className={`status-pill ${row.is_valid ? 'status-success' : 'status-danger'}`}><span />{row.is_valid ? 'Valid' : 'Invalid'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
          <p className="data-footnote">The endpoint reads one existing summary.json file. It does not rerun a benchmark or modify the source report.</p>
        </>
      ) : null}
    </>
  );
}
