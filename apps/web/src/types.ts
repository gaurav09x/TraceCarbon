export type EvidenceClass = 'measured' | 'estimated' | 'allocated' | 'synthetic';
export type MeasurementType = 'energy' | 'power' | 'carbon_emissions' | 'carbon_intensity';
export type CorrelationStatus = 'correlated' | 'ambiguous' | 'unmatched';

export interface ResourceIdentity {
  service_name?: string | null;
  service_namespace?: string | null;
  service_instance_id?: string | null;
  deployment_environment?: string | null;
  host_name?: string | null;
  host_id?: string | null;
  container_id?: string | null;
  container_name?: string | null;
  k8s_pod_name?: string | null;
  k8s_namespace?: string | null;
  k8s_node_name?: string | null;
  k8s_container_name?: string | null;
  k8s_deployment_name?: string | null;
  process_pid?: number | null;
  process_owner?: string | null;
  cloud_provider?: string | null;
  cloud_region?: string | null;
  cloud_platform?: string | null;
}

export interface StorageStatus {
  schema_version: number;
  spans: number;
  observations: number;
  allocations: number;
  allocation_runs: number;
  sci_reports: number;
  db_path: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  schema_version: string;
  api_version: string;
  storage: StorageStatus;
}

export interface AdapterInfo {
  id: string;
  name: string;
  kind: string;
  status: 'available' | 'planned' | string;
  source: string;
  source_version_checked: string | null;
  license: string;
  capabilities: string[];
  limitations: string[];
  required_permissions: string[];
  sample_command: string | null;
  documentation_url: string | null;
}

export interface AdaptersResponse {
  adapters: AdapterInfo[];
  available: string[];
  planned: string[];
}

export interface EvidenceBucket {
  count: number;
  joules: number;
  carbon_g: number;
}

export interface OverviewSource {
  source: string;
  observations: number;
  evidence_classes: EvidenceClass[];
  measurement_types: MeasurementType[];
  normalized_joules: number;
  latest_period_end: string | null;
}

export interface UnattributedSlice {
  observation_id: string;
  service_name: string;
  start: string;
  end: string;
  joules: number;
}

export interface AllocationRun {
  schema_version: string;
  run_id: string;
  policy: string;
  policy_version: string;
  policy_parameters: Record<string, unknown>;
  window_start: string;
  window_end: string;
  created_at: string;
  observations_considered: number;
  observations_allocated: number;
  observations_skipped: number;
  spans_considered: number;
  spans_allocated: number;
  matched_observation_joules: number;
  allocated_joules_total: number;
  unattributed_joules_total: number;
  conservation_ratio: number;
  unattributed: UnattributedSlice[];
  warnings: string[];
  engine_version: string;
}

export interface Overview {
  generated_at: string;
  totals: {
    spans: number;
    traces: number;
    services: number;
    error_spans: number;
    observations: number;
    sci_reports: number;
    sci_reports_complete: number;
    allocation_runs: number;
    allocations: number;
  };
  time_range: { spans_start: string | null; spans_end: string | null };
  observations_by_evidence_class: Record<string, EvidenceBucket>;
  sources: OverviewSource[];
  synthetic_data_present: boolean;
  synthetic_notice: string | null;
  latest_allocation_run: AllocationRun | null;
  latest_allocation_totals: {
    allocations: number;
    spans: number;
    traces: number;
    allocated_joules: number;
  } | null;
}

export interface CorrelationSummary {
  spans_considered: number;
  observations_available: number;
  status_counts: Record<CorrelationStatus, number>;
  basis_counts: Record<string, number>;
  by_service: Record<string, Record<string, number>>;
  policy_note: string;
}

export interface ServiceSummary {
  service_name: string;
  service_namespace: string | null;
  spans: number;
  traces: number;
  errors: number;
  error_rate: number;
  p50_duration_ms: number | null;
  p95_duration_ms: number | null;
  first_seen: string;
  last_seen: string;
  correlation: { correlated: number; ambiguous: number; unmatched: number };
  allocated_joules: number;
  allocated_spans: number;
  allocations: number;
  identities: Record<string, string[]>;
}

export interface ServicesResponse {
  services: ServiceSummary[];
  total: number;
}

export interface TraceSummary {
  trace_id: string;
  root_name: string;
  root_service: string;
  root_kind: string;
  start_time: string;
  end_time: string;
  duration_ms: number;
  span_count: number;
  services: string[];
  error_count: number;
  status: 'ok' | 'error';
  allocated_joules: number;
  correlation: { correlated: number; ambiguous: number; unmatched: number };
}

export interface TracesResponse {
  traces: TraceSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface SpanRecord {
  schema_version: string;
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  name: string;
  kind: string;
  service_name: string;
  start_time: string;
  end_time: string;
  duration_ms: number;
  status_code: string;
  attributes: Record<string, unknown>;
  resource_attributes: Record<string, unknown>;
  resource: ResourceIdentity;
  scope_name: string | null;
  scope_version: string | null;
  ingested_at: string;
}

export interface CorrelationMatch {
  observation_id: string;
  basis: string;
  overlap_seconds: number;
  observation_fraction_in_span_window: number;
  source: string;
  measurement_type: MeasurementType;
  value: number;
  unit: string;
  evidence_class: EvidenceClass;
  note: string;
}

export interface SpanCorrelation {
  trace_id: string;
  span_id: string;
  service_name: string;
  status: CorrelationStatus;
  basis: string | null;
  matches: CorrelationMatch[];
  candidate_observation_ids: string[];
  reason: string;
  warnings: string[];
}

export interface AllocationRecord {
  schema_version: string;
  allocation_id: string;
  run_id: string;
  policy: string;
  policy_version: string;
  policy_parameters: Record<string, unknown>;
  observation_ids: string[];
  trace_id: string;
  span_id: string;
  service_name: string;
  target_basis: string;
  allocated_joules: number;
  allocated_unit: string;
  evidence_class: EvidenceClass;
  basis: string;
  inputs: Record<string, unknown>;
  quality: { grade: string; warnings: string[]; limitations: string[] };
  assumptions: string[];
  limitations: string[];
  engine_version: string;
  computed_at: string;
}

export interface TraceSpanModel {
  span: SpanRecord;
  correlation: SpanCorrelation;
  allocations: AllocationRecord[];
  allocated_joules: number;
  allocated_share_of_trace: number;
}

export interface TraceDetail {
  trace_id: string;
  root: {
    span_id: string;
    name: string;
    service_name: string;
    start_time: string;
    end_time: string;
    duration_ms: number;
    status: 'ok' | 'error';
  };
  span_count: number;
  services: string[];
  correlation_totals: { correlated: number; ambiguous: number; unmatched: number };
  allocated_joules_total: number;
  allocated_note: string;
  spans: TraceSpanModel[];
}

export interface RawReference {
  source_file: string | null;
  row: number | null;
  imported_from: string | null;
  extra: Record<string, unknown>;
}

export interface MeasurementObservation {
  schema_version: string;
  observation_id: string;
  source: string;
  source_version: string | null;
  adapter: string;
  measurement_type: MeasurementType;
  value: number;
  unit: string;
  normalized_value: number;
  normalized_unit: string;
  target: ResourceIdentity;
  period_start: string;
  period_end: string;
  sampled_at: string | null;
  direct_measurement: boolean;
  method: string;
  evidence_class: EvidenceClass;
  collection_method: string;
  hardware: Record<string, unknown>;
  quality: { grade: string; warnings: string[]; limitations: string[] };
  raw_reference: RawReference;
  created_at: string;
}

export interface ObservationCoverageGap {
  start: string;
  end: string;
  duration_seconds: number;
  note: string;
}

export interface ObservationCoverage {
  series: { source: string; measurement_type: string; target: ResourceIdentity };
  series_observations: number;
  series_start: string;
  series_end: string;
  covered_seconds: number;
  missing_seconds: number;
  coverage_ratio: number;
  missing_intervals: ObservationCoverageGap[];
  missing_intervals_total: number;
  missing_intervals_truncated: boolean;
  note: string;
}

export interface ObservationCorrelationTrace {
  trace_id: string;
  root_name: string;
  root_service: string;
  start_time: string;
  end_time: string;
  span_count: number;
  services: string[];
  correlated_spans: number;
}

export interface ObservationCorrelation {
  correlated_spans: number;
  ambiguous_spans: number;
  traces_total: number;
  traces: ObservationCorrelationTrace[];
  traces_truncated: boolean;
  note: string;
}

export interface MeasurementDetail extends MeasurementObservation {
  derived_scalar: {
    label: string;
    value: number;
    unit: string;
    derivation: string;
  } | null;
  coverage?: ObservationCoverage;
  correlation?: ObservationCorrelation;
}

export interface MeasurementsResponse {
  measurements: MeasurementObservation[];
  total: number;
  limit: number;
  offset: number;
}

export interface AllocationsResponse {
  allocations: AllocationRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface AllocationRunsResponse {
  runs: AllocationRun[];
  total: number;
}

export interface AllocationRunDetailResponse {
  run: AllocationRun;
  allocations: AllocationRecord[];
  total: number;
  limit: number;
  offset: number;
  note: string;
}

export interface AllocationSummary {
  scope: { trace_id?: string | null; service_name?: string | null; span_id?: string | null };
  allocated_joules: number;
  allocated_kwh: number;
  spans: number;
  traces: number;
  allocations: number;
  observation_ids?: string[];
  run_ids?: string[];
  policy?: string;
  basis?: string;
  assumptions?: string[];
  limitations?: string[];
  evidence_class?: string;
  window_start?: string;
  window_end?: string;
  unattributed_joules_total?: number;
  conservation_ratio?: number;
  note?: string;
}

export interface SCIInputValue {
  value: number;
  unit: string;
  source: string;
  evidence_class: EvidenceClass;
  note?: string | null;
}

export interface SCICalculationRequest {
  boundary: string;
  functional_unit: string;
  r_value: number;
  period_start: string;
  period_end: string;
  energy?: SCIInputValue | null;
  carbon_intensity?: SCIInputValue | null;
  embodied?: SCIInputValue | null;
  assumptions?: string[];
  notes?: string | null;
}

export interface SCIStep {
  step: string;
  description: string;
  formula: string;
  value: number;
  unit: string;
}

export interface SCIReport {
  schema_version: string;
  report_id: string;
  specification: string;
  specification_version: string;
  iso_reference: string;
  status: 'complete' | 'incomplete';
  inputs: SCICalculationRequest;
  normalized: Record<string, number | null>;
  missing_inputs: string[];
  warnings: string[];
  steps: SCIStep[];
  operational_emissions_g: number | null;
  embodied_emissions_g: number | null;
  total_emissions_g: number | null;
  result: { sci_value: number; unit: string } | null;
  assumptions: string[];
  limitations: string[];
  disclaimer: string;
  created_at: string;
  engine_version: string;
  report_sha256: string;
}

export interface SCIReportsResponse {
  reports: SCIReport[];
  total: number;
  limit: number;
  offset: number;
}

export interface ImportPreviewItem {
  observation_id: string;
  source: string;
  measurement_type: MeasurementType;
  value: number;
  unit: string;
  normalized_value: number;
  normalized_unit: string;
  evidence_class: EvidenceClass;
  method: string;
  period_start: string;
  period_end: string;
  target: ResourceIdentity;
  quality_grade: string;
  warnings: string[];
}

export interface ImportResult {
  inserted: number;
  duplicates_skipped: number;
  total_parsed: number;
  sources: string[];
  evidence_classes: string[];
  synthetic: boolean;
  adapter: string;
  preview: ImportPreviewItem[];
  preview_truncated: boolean;
}

export interface PolicyParameter {
  name: string;
  value: unknown;
  description: string;
}

export interface AllocationPolicyInfo {
  id: string;
  version: string;
  title: string;
  description: string;
  basis: string;
  default: boolean;
  assumptions: string[];
  limitations: string[];
  parameters: PolicyParameter[];
}

export interface AllocationPoliciesResponse {
  default: string;
  policies: AllocationPolicyInfo[];
}

export interface AllocationPolicyProvenance {
  policy: string;
  policy_version: string | null;
  policy_parameters: Record<string, unknown>;
  basis: string | null;
  registered: boolean;
  title: string | null;
  assumptions: string[];
  limitations: string[];
}

export interface AllocationPolicyTotal {
  policy: string;
  policy_version: string | null;
  policy_parameters: Record<string, unknown>;
  basis: string | null;
  allocated_joules: number;
  allocated_kwh: number;
  unattributed_joules: number;
  unattributed_kwh: number;
  matched_observation_joules: number;
  conservation_ratio: number;
  services: number;
  spans: number;
  allocations: number;
  windows: number;
  incomplete_windows: number;
}

export interface AllocationBreakdownWindow {
  observation_id: string;
  window_start: string;
  window_end: string;
  observation_source: string;
  observation_evidence_class: EvidenceClass | null;
  observation_energy_joules: number;
  observation_allocated_joules_total: number;
  unattributed_joules: number;
  conservation_ratio: number;
  fully_attributed: boolean;
  allocated_joules: number;
  allocated_kwh: number;
  share_fraction_of_observation: number;
  spans: number;
  traces: number;
  allocations: number;
  run_ids: string[];
  target_bases: string[];
  quality_grades: string[];
}

export interface AllocationBreakdownService {
  service_name: string;
  policy: string;
  policy_version: string | null;
  policy_parameters: Record<string, unknown>;
  basis: string | null;
  evidence_class: string;
  allocated_joules: number;
  allocated_kwh: number;
  spans: number;
  traces: number;
  allocations: number;
  windows: AllocationBreakdownWindow[];
  incomplete_windows: number;
  assumptions: string[];
  limitations: string[];
}

export interface AllocationBreakdownUnattributed {
  observation_id: string;
  service_name: string;
  window_start: string;
  window_end: string;
  unattributed_joules: number;
  unattributed_kwh: number;
  observation_energy_joules: number;
  observation_allocated_joules_total: number;
  run_id: string | null;
  policy: string;
  policy_version: string | null;
}

export interface AllocationBreakdownUnallocated {
  observation_id: string;
  service_name: string;
  source: string;
  window_start: string;
  window_end: string;
  observation_evidence_class: EvidenceClass | null;
  observation_energy_joules: number;
  reason: string;
}

export interface AllocationByServiceResponse {
  scope: {
    start: string | null;
    end: string | null;
    service_name: string | null;
    policy: string | null;
  };
  evidence_class: 'allocated';
  note: string;
  mixed_policies: boolean;
  policies: AllocationPolicyProvenance[];
  totals_by_policy: AllocationPolicyTotal[];
  services: AllocationBreakdownService[];
  unattributed: AllocationBreakdownUnattributed[];
  unallocated_observations: AllocationBreakdownUnallocated[];
}

export interface KeplerFetchSummary {
  adapter: string;
  metric: string;
  zone: string;
  query_url: string;
  promql: string;
  query_start: string;
  query_end: string;
  query_step: string;
  series: number;
  samples: number;
  skipped_non_finite: number;
}

export interface KeplerFetchResponse {
  fetch: KeplerFetchSummary;
  import: ImportResult;
}

export interface ScaphandreFetchSummary {
  adapter: string;
  metric: string;
  metric_type: 'counter' | 'gauge' | string;
  query_url: string;
  promql: string;
  query_start: string;
  query_end: string;
  query_step: string;
  series: number;
  samples: number;
  skipped_non_finite: number;
}

export interface ScaphandreFetchResponse {
  fetch: ScaphandreFetchSummary;
  import: ImportResult;
}
