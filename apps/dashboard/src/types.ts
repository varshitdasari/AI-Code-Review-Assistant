export type ReviewFinding = {
  id: number;
  category: string;
  rule_id: string;
  title: string;
  severity: 'critical' | 'high' | 'medium' | 'low' | string;
  confidence: number;
  file_path: string;
  line_number: number;
  evidence: string | null;
  description: string | null;
  comment_published: boolean;
  github_comment_url: string | null;
  created_at: string | null;
};

export type PRReview = {
  id: number;
  repository: string;
  pr_number: number;
  pr_title: string | null;
  author: string | null;
  head_sha: string;
  trigger_source: string;
  status: 'processing' | 'processed' | 'failed' | 'partial' | string;
  started_at: string | null;
  finished_at: string | null;
  files_reviewed: number;
  comments_posted: number;
  findings_count: number;
};

export type ReviewEvent = PRReview;

export type ReviewDetail = PRReview & {
  base_ref: string | null;
  head_ref: string | null;
  summary: string | null;
  findings: ReviewFinding[];
};

export type ReviewListResponse = {
  items: PRReview[];
  count: number;
  limit: number;
  offset: number;
};

export type ReviewFilters = {
  q?: string;
  repository?: string;
  status?: string;
  severity?: string;
  dateFrom?: string;
  dateTo?: string;
  limit?: number;
  offset?: number;
};

export type Hotspot = {
  repository: string;
  file_path: string;
  findings_count: number;
  weighted_score: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  security_count: number;
  quality_count: number;
  latest_finding_at: string | null;
};

export type HotspotResponse = {
  available: boolean;
  items: Hotspot[];
  count: number;
  limit: number;
  offset: number;
  message: string;
};

export type HotspotFilters = {
  repository?: string;
  dateFrom?: string;
  dateTo?: string;
  limit?: number;
  offset?: number;
};

export type SeverityCount = { severity: string; count: number };
export type CategoryCount = { category: string; count: number };
export type ActivityPoint = { date: string; reviews: number };

export type Overview = {
  generated_at: string;
  metrics: {
    total_reviews: number;
    successful_reviews: number;
    failed_reviews: number;
    repositories: number;
    indexed_files: number;
    total_findings: number;
    critical_findings: number;
    high_findings: number;
  };
  findings_by_severity: SeverityCount[];
  findings_by_category: CategoryCount[];
  activity_over_time: ActivityPoint[];
  recent_activity: PRReview[];
};

export type Repository = {
  id: number;
  full_name: string;
  default_branch: string | null;
  last_indexed_sha: string | null;
  indexed_file_count: number;
  chunk_count: number;
  symbol_count: number;
  import_count: number;
  reference_count: number;
  created_at: string | null;
  updated_at: string | null;
};

export type EvaluationModel = {
  model_id: string | null;
  display_name: string | null;
  provider: string | null;
  model?: string | null;
  variant: string | null;
  case_count: number | null;
  tp: number | null;
  fp: number | null;
  fn: number | null;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  f1_ci_95_low: number | null;
  f1_ci_95_high: number | null;
  file_localization_accuracy: number | null;
  line_localization_accuracy: number | null;
  judge_mean_explanation_quality: number | null;
  case_failure_rate: number | null;
  failed_or_partial_cases: number | null;
  expected_findings: number | null;
  predicted_findings: number | null;
  clean_case_accuracy: number | null;
  is_valid: boolean;
};

export type EvaluationAblation = {
  model_id: string | null;
  display_name: string | null;
  variant: string | null;
  critic_enabled: boolean | null;
  rag_enabled: boolean | null;
  tp: number | null;
  fp: number | null;
  fn: number | null;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  case_failure_rate?: number | null;
  failed_or_partial_cases?: number | null;
  expected_findings?: number | null;
  predicted_findings?: number | null;
  clean_case_accuracy?: number | null;
  is_valid?: boolean;
};

export type EvaluationRun = {
  run_id: string;
  split: string | null;
  created_at: string;
  models: EvaluationModel[];
  ablations: EvaluationAblation[];
  case_failure_rate: number | null;
  failed_or_partial_cases: number | null;
  expected_findings: number | null;
  predicted_findings: number | null;
  clean_case_accuracy: number | null;
  is_valid: boolean;
  judge_mean_explanation_quality: number | null;
  judge_error_count: number;
};

export type EvaluationListResponse = {
  available: boolean;
  items: EvaluationRun[];
  count: number;
  limit: number;
  offset: number;
  message?: string;
};
