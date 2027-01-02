import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { setAuthToken } from '../auth';
import type {
  AdaptersResponse,
  AllocationByServiceResponse,
  AllocationPoliciesResponse,
  AllocationRecord,
  AllocationRun,
  CorrelationSummary,
  HealthResponse,
  KeplerFetchResponse,
  MeasurementDetail,
  MeasurementsResponse,
  Overview,
  SCIReport,
  SCIReportsResponse,
  ScaphandreFetchResponse,
  ServicesResponse,
  TraceDetail,
  TracesResponse,
} from '../types';

const HEALTH: HealthResponse = {
  status: 'ok',
  version: '0.1.0',
  schema_version: '1',
  api_version: 'v1',
  storage: {
    schema_version: 1,
    spans: 2,
    observations: 1,
    allocations: 1,
    allocation_runs: 1,
    sci_reports: 0,
    db_path: 'data/test.db',
  },
};

const OVERVIEW: Overview = {
  generated_at: '2026-12-27T00:00:00Z',
  totals: {
    spans: 2,
    traces: 1,
    services: 2,
    error_spans: 0,
    observations: 1,
    sci_reports: 0,
    sci_reports_complete: 0,
    allocation_runs: 1,
    allocations: 1,
  },
  time_range: { spans_start: '2026-03-01T12:00:00Z', spans_end: '2026-03-01T12:00:04Z' },
  observations_by_evidence_class: {
    synthetic: { count: 1, joules: 400, carbon_g: 0 },
  },
  sources: [
    {
      source: 'synthetic.fixture',
      observations: 1,
      evidence_classes: ['synthetic'],
      measurement_types: ['energy'],
      normalized_joules: 400,
      latest_period_end: '2026-03-01T12:00:10Z',
    },
  ],
  synthetic_data_present: true,
  synthetic_notice: 'This ledger contains synthetic demo data.',
  latest_allocation_run: null,
  latest_allocation_totals: { allocations: 1, spans: 1, traces: 1, allocated_joules: 400 },
};

const SERVICES: ServicesResponse = {
  services: [
    {
      service_name: 'storefront',
      service_namespace: 'synthetic',
      spans: 2,
      traces: 1,
      errors: 0,
      error_rate: 0,
      p50_duration_ms: 2000,
      p95_duration_ms: 4000,
      first_seen: '2026-03-01T12:00:00Z',
      last_seen: '2026-03-01T12:00:04Z',
      correlation: { correlated: 1, ambiguous: 0, unmatched: 1 },
      allocated_joules: 400,
      allocated_spans: 1,
      allocations: 1,
      identities: { container_id: ['ctr-storefront-01'], host_name: ['demo-host'] },
    },
  ],
  total: 1,
};

const CORRELATION: CorrelationSummary = {
  spans_considered: 2,
  observations_available: 1,
  status_counts: { correlated: 1, ambiguous: 0, unmatched: 1 },
  basis_counts: { container_id: 1 },
  by_service: { storefront: { correlated: 1, unmatched: 1 } },
  policy_note: 'Strongest shared identity wins; competing observations make a span ambiguous.',
};

const TRACES: TracesResponse = {
  traces: [
    {
      trace_id: 'a'.repeat(32),
      root_name: 'POST /checkout',
      root_service: 'storefront',
      root_kind: 'SERVER',
      start_time: '2026-03-01T12:00:00Z',
      end_time: '2026-03-01T12:00:04Z',
      duration_ms: 4000,
      span_count: 2,
      services: ['storefront'],
      error_count: 0,
      status: 'ok',
      allocated_joules: 400,
      correlation: { correlated: 1, ambiguous: 0, unmatched: 1 },
    },
  ],
  total: 1,
  limit: 25,
  offset: 0,
};

const traceDetail = (): TraceDetail => {
  const baseSpan = {
    schema_version: '1',
    trace_id: 'a'.repeat(32),
    kind: 'SERVER',
    start_time: '2026-03-01T12:00:00Z',
    attributes: { 'http.method': 'POST' },
    resource_attributes: { 'service.name': 'storefront' },
    scope_name: 'demo',
    scope_version: '1.0',
    ingested_at: '2026-03-01T12:00:05Z',
  };
  return {
    trace_id: 'a'.repeat(32),
    root: {
      span_id: '1111111111111111',
      name: 'POST /checkout',
      service_name: 'storefront',
      start_time: '2026-03-01T12:00:00Z',
      end_time: '2026-03-01T12:00:04Z',
      duration_ms: 4000,
      status: 'ok',
    },
    span_count: 2,
    services: ['storefront', 'payments'],
    correlation_totals: { correlated: 1, ambiguous: 0, unmatched: 1 },
    allocated_joules_total: 400,
    allocated_note: 'Allocated shares come from the concurrent-equal-share policy and are not measurements.',
    spans: [
      {
        span: {
          ...baseSpan,
          span_id: '1111111111111111',
          parent_span_id: null,
          name: 'POST /checkout',
          service_name: 'storefront',
          end_time: '2026-03-01T12:00:04Z',
          duration_ms: 4000,
          status_code: 'STATUS_CODE_UNSET',
          resource: { service_name: 'storefront', container_id: 'ctr-storefront-01', host_name: 'demo-host' },
        },
        correlation: {
          trace_id: 'a'.repeat(32),
          span_id: '1111111111111111',
          service_name: 'storefront',
          status: 'correlated',
          basis: 'container_id',
          matches: [
            {
              observation_id: 'obs-1',
              basis: 'container_id',
              overlap_seconds: 4,
              observation_fraction_in_span_window: 0.4,
              source: 'synthetic.fixture',
              measurement_type: 'energy',
              value: 1000,
              unit: 'J',
              evidence_class: 'synthetic',
              note: 'fixture window',
            },
          ],
          candidate_observation_ids: ['obs-1'],
          reason: 'Matched on container_id ctr-storefront-01.',
          warnings: [],
        },
        allocations: [
          {
            schema_version: '1',
            allocation_id: 'alloc-1',
            run_id: 'run-1',
            policy: 'concurrent-equal-share',
            policy_version: 'v1',
            policy_parameters: {},
            observation_ids: ['obs-1'],
            trace_id: 'a'.repeat(32),
            span_id: '1111111111111111',
            service_name: 'storefront',
            target_basis: 'container_id',
            allocated_joules: 400,
            allocated_unit: 'J',
            evidence_class: 'allocated',
            basis: 'Equal share of 1000 J over 4 s across 1 active eligible span.',
            inputs: { active_spans: 1, window_seconds: 4 },
            quality: { grade: 'medium', warnings: [], limitations: ['Policy allocation, not a measurement.'] },
            assumptions: ['Uniform power within the observation window.'],
            limitations: ['Synthetic fixture; not a real system.'],
            engine_version: '0.1.0',
            computed_at: '2026-03-01T12:00:10Z',
          },
        ],
        allocated_joules: 400,
        allocated_share_of_trace: 1,
      },
      {
        span: {
          ...baseSpan,
          span_id: '2222222222222222',
          parent_span_id: '1111111111111111',
          name: 'charge card',
          service_name: 'payments',
          start_time: '2026-03-01T12:00:01Z',
          end_time: '2026-03-01T12:00:02Z',
          duration_ms: 1000,
          status_code: 'STATUS_CODE_ERROR',
          resource: { service_name: 'payments' },
        },
        correlation: {
          trace_id: 'a'.repeat(32),
          span_id: '2222222222222222',
          service_name: 'payments',
          status: 'unmatched',
          basis: null,
          matches: [],
          candidate_observation_ids: [],
          reason: 'No stored observation shares an identity tier or overlaps this span window.',
          warnings: [],
        },
        allocations: [],
        allocated_joules: 0,
        allocated_share_of_trace: 0,
      },
    ],
  };
};

const OBSERVATION: MeasurementDetail = {
  schema_version: '1',
  observation_id: 'obs-1',
  source: 'synthetic.fixture',
  source_version: '1',
  adapter: 'synthetic.fixture',
  measurement_type: 'power',
  value: 150,
  unit: 'W',
  normalized_value: 150,
  normalized_unit: 'W',
  target: { container_id: 'ctr-storefront-01', host_name: 'demo-host' },
  period_start: '2026-03-01T12:00:00Z',
  period_end: '2026-03-01T12:00:10Z',
  sampled_at: null,
  direct_measurement: true,
  method: 'synthetic_fixture',
  evidence_class: 'synthetic',
  collection_method: 'generated',
  hardware: { cpu_model: 'synthetic CPU' },
  quality: { grade: 'low', warnings: ['Synthetic fixture.'], limitations: ['Not a real measurement.'] },
  raw_reference: { source_file: 'synthetic', row: null, imported_from: 'demo', extra: {} },
  created_at: '2026-03-01T12:00:11Z',
  derived_scalar: {
    label: 'Window energy',
    value: 1500,
    unit: 'J',
    derivation: 'power × window duration',
  },
  coverage: {
    series: {
      source: 'synthetic.fixture',
      measurement_type: 'power',
      target: { container_id: 'ctr-storefront-01', host_name: 'demo-host' },
    },
    series_observations: 3,
    series_start: '2026-03-01T12:00:00Z',
    series_end: '2026-03-01T12:20:00Z',
    covered_seconds: 900,
    missing_seconds: 300,
    coverage_ratio: 0.75,
    missing_intervals: [
      {
        start: '2026-03-01T12:10:00Z',
        end: '2026-03-01T12:15:00Z',
        duration_seconds: 300,
        note: 'No stored window of this series covers this interval.',
      },
    ],
    missing_intervals_total: 1,
    missing_intervals_truncated: false,
    note: 'Missing intervals are gaps between consecutive stored windows with the same source, measurement type and exact target.',
  },
  correlation: {
    correlated_spans: 2,
    ambiguous_spans: 1,
    traces_total: 1,
    traces: [
      {
        trace_id: 'a'.repeat(32),
        root_name: 'POST /checkout',
        root_service: 'storefront',
        start_time: '2026-03-01T12:00:00Z',
        end_time: '2026-03-01T12:00:01Z',
        span_count: 3,
        services: ['storefront'],
        correlated_spans: 2,
      },
    ],
    traces_truncated: false,
    note: 'Spans listed here currently correlate with this observation under the stored-data rules.',
  },
};

const MEASUREMENTS: MeasurementsResponse = {
  measurements: [OBSERVATION],
  total: 1,
  limit: 25,
  offset: 0,
};

const ADAPTERS: AdaptersResponse = {
  adapters: [
    {
      id: 'codecarbon-csv',
      name: 'CodeCarbon CSV',
      kind: 'file',
      status: 'available',
      source: 'CodeCarbon',
      source_version_checked: 'v3.3.3',
      license: 'MIT',
      capabilities: ['Reads emissions.csv'],
      limitations: ['Modelled estimate, not a direct measurement.'],
      required_permissions: ['Read the exported file'],
      sample_command: 'tracecarbon import codecarbon-csv emissions.csv',
      documentation_url: 'https://github.com/mlco2/codecarbon',
    },
    {
      id: 'scaphandre-prometheus',
      name: 'Scaphandre Prometheus',
      kind: 'import',
      status: 'available',
      source: 'Scaphandre',
      source_version_checked: 'v1.0.3 (2026-07-17)',
      license: 'Apache-2.0',
      capabilities: ['Parses timestamped Scaphandre Prometheus samples'],
      limitations: ['Per-process power is an estimated share.'],
      required_permissions: ['Read the exported file'],
      sample_command: 'tracecarbon import scaphandre-prometheus scaphandre_snapshot.txt --host demo-host',
      documentation_url: 'https://github.com/hubblo-org/scaphandre',
    },
    {
      id: 'green-metrics-tool-export',
      name: 'Green Metrics Tool runtime energy',
      kind: 'import',
      status: 'available',
      source: 'Green Metrics Tool',
      source_version_checked: 'v5.0 (2026-12-09)',
      license: 'AGPL-3.0 (upstream). Imports exported data only.',
      capabilities: ['Reads a single run’s runtime energy totals.'],
      limitations: ['Container shares overlap the machine total. Do not sum the two scopes.'],
      required_permissions: ['Read access to the saved JSON file.'],
      sample_command: 'tracecarbon import green-metrics-tool-export runtime.json --host demo-host',
      documentation_url: 'https://docs.green-coding.io/docs/measuring/measuring-containers/',
    },
    {
      id: 'spanergy',
      name: 'Spanergy post-processing',
      kind: 'planned',
      status: 'planned',
      source: 'Spanergy research artifact (CCGrid 2026)',
      source_version_checked: 'arXiv:2607.24902 (checked 2026-12-27)',
      license: 'See artifact (Zenodo record 18677258)',
      capabilities: [],
      limitations: [],
      required_permissions: [],
      sample_command: null,
      documentation_url: null,
    },
  ],
  available: ['codecarbon-csv', 'scaphandre-prometheus', 'green-metrics-tool-export'],
  planned: ['spanergy'],
};

const POLICIES: AllocationPoliciesResponse = {
  default: 'concurrent-equal-share/v1',
  policies: [
    {
      id: 'concurrent-equal-share/v1',
      version: '1',
      title: 'Concurrent equal share',
      description: 'Each observation window is divided equally among the eligible spans active in it.',
      basis: 'equal_time_share',
      default: true,
      assumptions: ['Uniform power within the observation window.'],
      limitations: ['Policy share, not a measurement.'],
      parameters: [],
    },
    {
      id: 'cpu-time-weighted/v1',
      version: '1',
      title: 'CPU-time weighted',
      description: 'Eligible spans share each window in proportion to declared CPU time or span duration.',
      basis: 'cpu_time',
      default: false,
      assumptions: ['Weights follow declared CPU time or span duration.'],
      limitations: ['Wall-clock fallback is a proxy for CPU time.'],
      parameters: [
        { name: 'cpu_time_attribute', value: 'tracecarbon.cpu_time_ms', description: 'Span attribute holding CPU time in milliseconds.' },
        { name: 'weight_unit', value: 'ms', description: 'Unit of the weight.' },
        { name: 'fallback_weight_basis', value: 'span_duration_ms', description: 'Used when the attribute is missing.' },
      ],
    },
  ],
};

const BREAKDOWN: AllocationByServiceResponse = {
  scope: { start: null, end: null, service_name: null, policy: null },
  evidence_class: 'allocated',
  note: 'Current stored allocation shares grouped by service, policy and observation window. Shares are policy results, not measurements.',
  mixed_policies: true,
  policies: [
    {
      policy: 'concurrent-equal-share/v1',
      policy_version: '1',
      policy_parameters: {},
      basis: 'equal_time_share',
      registered: true,
      title: 'Concurrent equal share',
      assumptions: ['Uniform power within the observation window.'],
      limitations: ['Policy share, not a measurement.'],
    },
    {
      policy: 'cpu-time-weighted/v1',
      policy_version: '1',
      policy_parameters: { cpu_time_attribute: 'tracecarbon.cpu_time_ms' },
      basis: 'cpu_time',
      registered: true,
      title: 'CPU-time weighted',
      assumptions: ['Weights follow declared CPU time or span duration.'],
      limitations: ['Wall-clock fallback is a proxy for CPU time.'],
    },
  ],
  totals_by_policy: [
    {
      policy: 'concurrent-equal-share/v1',
      policy_version: '1',
      policy_parameters: {},
      basis: 'equal_time_share',
      allocated_joules: 400,
      allocated_kwh: 400 / 3_600_000,
      unattributed_joules: 0,
      unattributed_kwh: 0,
      matched_observation_joules: 400,
      conservation_ratio: 1,
      services: 1,
      spans: 1,
      allocations: 1,
      windows: 1,
      incomplete_windows: 0,
    },
    {
      policy: 'cpu-time-weighted/v1',
      policy_version: '1',
      policy_parameters: { cpu_time_attribute: 'tracecarbon.cpu_time_ms' },
      basis: 'cpu_time',
      allocated_joules: 30,
      allocated_kwh: 30 / 3_600_000,
      unattributed_joules: 30,
      unattributed_kwh: 30 / 3_600_000,
      matched_observation_joules: 60,
      conservation_ratio: 0.5,
      services: 1,
      spans: 1,
      allocations: 1,
      windows: 1,
      incomplete_windows: 1,
    },
  ],
  services: [
    {
      service_name: 'storefront',
      policy: 'concurrent-equal-share/v1',
      policy_version: '1',
      policy_parameters: {},
      basis: 'equal_time_share',
      evidence_class: 'allocated',
      allocated_joules: 400,
      allocated_kwh: 400 / 3_600_000,
      spans: 1,
      traces: 1,
      allocations: 1,
      incomplete_windows: 0,
      assumptions: ['Uniform power within the observation window.'],
      limitations: ['Policy share, not a measurement.'],
      windows: [
        {
          observation_id: 'obs-1',
          window_start: '2026-03-01T12:00:00Z',
          window_end: '2026-03-01T12:00:10Z',
          observation_source: 'synthetic.fixture',
          observation_evidence_class: 'synthetic',
          observation_energy_joules: 1000,
          observation_allocated_joules_total: 400,
          unattributed_joules: 0,
          conservation_ratio: 1,
          fully_attributed: true,
          allocated_joules: 400,
          allocated_kwh: 400 / 3_600_000,
          share_fraction_of_observation: 0.4,
          spans: 1,
          traces: 1,
          allocations: 1,
          run_ids: ['run-equal-1'],
          target_bases: ['container_id'],
          quality_grades: ['medium'],
        },
      ],
    },
    {
      service_name: 'storefront',
      policy: 'cpu-time-weighted/v1',
      policy_version: '1',
      policy_parameters: { cpu_time_attribute: 'tracecarbon.cpu_time_ms', weight_unit: 'ms', fallback_weight_basis: 'span_duration_ms' },
      basis: 'cpu_time',
      evidence_class: 'allocated',
      allocated_joules: 30,
      allocated_kwh: 30 / 3_600_000,
      spans: 1,
      traces: 1,
      allocations: 1,
      incomplete_windows: 1,
      assumptions: ['Weights follow declared CPU time or span duration.'],
      limitations: ['Wall-clock fallback is a proxy for CPU time.'],
      windows: [
        {
          observation_id: 'obs-2',
          window_start: '2026-03-01T12:00:20Z',
          window_end: '2026-03-01T12:00:30Z',
          observation_source: 'powerjoular.csv',
          observation_evidence_class: 'measured',
          observation_energy_joules: 60,
          observation_allocated_joules_total: 30,
          unattributed_joules: 30,
          conservation_ratio: 0.5,
          fully_attributed: false,
          allocated_joules: 30,
          allocated_kwh: 30 / 3_600_000,
          share_fraction_of_observation: 0.5,
          spans: 1,
          traces: 1,
          allocations: 1,
          run_ids: ['run-weighted-1'],
          target_bases: ['host_id'],
          quality_grades: ['medium'],
        },
      ],
    },
  ],
  unattributed: [
    {
      observation_id: 'obs-2',
      service_name: 'checkout',
      window_start: '2026-03-01T12:00:20Z',
      window_end: '2026-03-01T12:00:30Z',
      unattributed_joules: 30,
      unattributed_kwh: 30 / 3_600_000,
      observation_energy_joules: 60,
      observation_allocated_joules_total: 30,
      run_id: 'run-weighted-1',
      policy: 'cpu-time-weighted/v1',
      policy_version: '1',
    },
  ],
  unallocated_observations: [
    {
      observation_id: 'obs-3',
      service_name: 'checkout',
      source: 'powerjoular.csv',
      window_start: '2026-03-01T12:05:00Z',
      window_end: '2026-03-01T12:06:00Z',
      observation_evidence_class: 'measured',
      observation_energy_joules: 12,
      reason: 'no current allocation shares or unattributed slice: run an allocation, or the observation was skipped',
    },
  ],
};

function breakdownFor(url: URL): AllocationByServiceResponse {
  const policy = url.searchParams.get('policy');
  const service = url.searchParams.get('service');
  const start = url.searchParams.get('start');
  const end = url.searchParams.get('end');
  const totals = policy ? BREAKDOWN.totals_by_policy.filter((total) => total.policy === policy) : BREAKDOWN.totals_by_policy;
  return {
    ...BREAKDOWN,
    scope: { start, end, service_name: service, policy },
    mixed_policies: totals.length > 1,
    totals_by_policy: totals,
    services: service ? BREAKDOWN.services.filter((item) => item.service_name === service) : BREAKDOWN.services,
  };
}

const ARCHIVED_RUN: AllocationRun = {
  schema_version: '1',
  run_id: 'alr-archived-1',
  policy: 'cpu-time-weighted/v1',
  policy_version: '1',
  policy_parameters: { cpu_time_attribute: 'tracecarbon.cpu_time_ms', weight_unit: 'ms' },
  window_start: '2026-03-01T12:00:00Z',
  window_end: '2026-03-01T12:00:30Z',
  created_at: '2026-03-01T12:05:00Z',
  observations_considered: 2,
  observations_allocated: 1,
  observations_skipped: 1,
  spans_considered: 3,
  spans_allocated: 2,
  matched_observation_joules: 60,
  allocated_joules_total: 30,
  unattributed_joules_total: 30,
  conservation_ratio: 0.5,
  unattributed: [],
  warnings: ['One observation had no eligible spans in the window.'],
  engine_version: '0.3.0',
};

const EMPTY_HISTORY_RUN: AllocationRun = {
  ...ARCHIVED_RUN,
  run_id: 'alr-no-history',
  policy: 'concurrent-equal-share/v1',
  policy_parameters: {},
};

const NO_ALLOCATIONS_RUN: AllocationRun = {
  ...ARCHIVED_RUN,
  run_id: 'alr-no-allocations',
  observations_allocated: 1,
  observations_skipped: 1,
  spans_allocated: 0,
  allocated_joules_total: 0,
  unattributed_joules_total: 60,
  conservation_ratio: 0,
  warnings: ['No eligible spans in the window.'],
};

const ARCHIVED_SHARE: AllocationRecord = {
  schema_version: '1',
  allocation_id: 'alh-1',
  run_id: 'alr-archived-1',
  policy: 'cpu-time-weighted/v1',
  policy_version: '1',
  policy_parameters: { cpu_time_attribute: 'tracecarbon.cpu_time_ms', weight_unit: 'ms' },
  observation_ids: ['obs-2'],
  trace_id: 'a'.repeat(32),
  span_id: '1111111111111111',
  service_name: 'storefront',
  target_basis: 'host_id',
  allocated_joules: 30,
  allocated_unit: 'J',
  evidence_class: 'allocated',
  basis: 'Weighted share by CPU time.',
  inputs: { cpu_time_ms: 20 },
  quality: { grade: 'medium', warnings: [], limitations: ['Policy allocation, not a measurement.'] },
  assumptions: ['Weights follow declared CPU time.'],
  limitations: ['Archived share; not recomputed.'],
  engine_version: '0.3.0',
  computed_at: '2026-03-01T12:05:00Z',
};

const KEPLER_RESULT: KeplerFetchResponse = {
  fetch: {
    adapter: 'kepler-prometheus',
    metric: 'kepler_container_cpu_joules_total',
    zone: 'package',
    query_url: 'http://127.0.0.1:9090/api/v1/query_range',
    promql: 'kepler_container_cpu_joules_total{zone="package"}',
    query_start: '2026-03-01T12:00:00Z',
    query_end: '2026-03-01T12:00:30Z',
    query_step: '15s',
    series: 2,
    samples: 5,
    skipped_non_finite: 0,
  },
  import: {
    inserted: 3,
    duplicates_skipped: 0,
    total_parsed: 3,
    sources: ['kepler'],
    evidence_classes: ['measured'],
    synthetic: false,
    adapter: 'kepler-prometheus',
    preview: [],
    preview_truncated: false,
  },
};

const SCAPHANDRE_RESULT: ScaphandreFetchResponse = {
  fetch: {
    adapter: 'scaphandre-prometheus',
    metric: 'scaph_host_power_microwatts',
    metric_type: 'gauge',
    query_url: 'http://127.0.0.1:9090/api/v1/query_range',
    promql: 'scaph_host_power_microwatts',
    query_start: '2026-03-01T12:00:00Z',
    query_end: '2026-03-01T12:00:30Z',
    query_step: '15s',
    series: 1,
    samples: 3,
    skipped_non_finite: 0,
  },
  import: {
    inserted: 2,
    duplicates_skipped: 0,
    total_parsed: 2,
    sources: ['scaphandre'],
    evidence_classes: ['measured'],
    synthetic: false,
    adapter: 'scaphandre-prometheus',
    preview: [],
    preview_truncated: false,
  },
};

function jsonResponse(payload: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(headers),
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  } as unknown as Response;
}

function buildReport(request: Record<string, unknown>): SCIReport {
  const toKwh = (input: { value: number; unit: string } | null | undefined): number | null => {
    if (!input) return null;
    const factor: Record<string, number> = { J: 1 / 3_600_000, kJ: 1 / 3600, MJ: 1 / 3.6, Wh: 1 / 1000, kWh: 1, MWh: 1000 };
    return input.value * (factor[input.unit] ?? 1);
  };
  const toG = (input: { value: number; unit: string } | null | undefined): number | null => {
    if (!input) return null;
    const factor: Record<string, number> = { mgCO2e: 1e-3, gCO2e: 1, kgCO2e: 1000, tCO2e: 1e6 };
    return input.value * (factor[input.unit] ?? 1);
  };
  const energy = request.energy as { value: number; unit: string } | null;
  const intensity = request.carbon_intensity as { value: number; unit: string } | null;
  const embodied = request.embodied as { value: number; unit: string } | null;
  const e = toKwh(energy);
  const i = intensity ? intensity.value : null;
  const m = toG(embodied);
  const r = request.r_value as number;
  const missing: string[] = [];
  if (e == null) missing.push('E');
  if (i == null) missing.push('I');
  if (m == null) missing.push('M');
  const o = e != null && i != null ? e * i : null;
  const c = o != null && m != null ? o + m : null;
  const complete = missing.length === 0 && c != null;
  const fu = request.functional_unit as string;
  return {
    schema_version: '1',
    report_id: 'rep-test-1',
    specification: 'Software Carbon Intensity (SCI) Specification',
    specification_version: '1.1.0',
    iso_reference: 'ISO/IEC 21031:2024',
    status: complete ? 'complete' : 'incomplete',
    inputs: request as unknown as SCIReport['inputs'],
    normalized: {
      energy_kwh: e,
      carbon_intensity_g_per_kwh: i,
      embodied_g: m,
    },
    missing_inputs: missing,
    warnings: complete ? ['Energy (E) comes from synthetic fixture data; this result demonstrates the calculation only.'] : [],
    steps: complete
      ? [
          { step: 'operational', description: 'Operational emissions', formula: 'O = E × I', value: o as number, unit: 'gCO2e' },
          { step: 'sci', description: 'Software Carbon Intensity', formula: 'SCI = C / R', value: (c as number) / r, unit: `gCO2e per ${fu}` },
        ]
      : [],
    operational_emissions_g: o,
    embodied_emissions_g: m,
    total_emissions_g: c,
    result: complete ? { sci_value: (c as number) / r, unit: `gCO2e per ${fu}` } : null,
    assumptions: (request.assumptions as string[]) ?? [],
    limitations: ['Synthetic fixture inputs.'],
    disclaimer: 'This report does not constitute an ISO/IEC 21031:2024 certification.',
    created_at: '2026-12-27T00:00:00Z',
    engine_version: '0.1.0',
    report_sha256: 'f'.repeat(64),
  };
}

let reports: SCIReport[] = [];
type ArchivedMode = 'ok' | 'empty' | 'fail' | 'unauthorized' | 'pending';
let archivedMode: ArchivedMode = 'ok';

const ARCHIVED_NOTE =
  'Per-run allocation shares archived at run time. Shares are policy results, not measurements, and are never summed across runs, policies or observation windows.';

function archivedRunDetail(url: URL, path: string): Response {
  const runId = decodeURIComponent(path.slice('/api/v1/allocations/runs/'.length));
  const run = [ARCHIVED_RUN, EMPTY_HISTORY_RUN, NO_ALLOCATIONS_RUN].find((item) => item.run_id === runId);
  if (!run) return jsonResponse({ detail: `allocation run ${runId} not found` }, 404);
  const limit = Number(url.searchParams.get('limit') ?? 50);
  const offset = Number(url.searchParams.get('offset') ?? 0);
  if (run.run_id === EMPTY_HISTORY_RUN.run_id || run.run_id === NO_ALLOCATIONS_RUN.run_id) {
    return jsonResponse({ run, allocations: [], total: 0, limit, offset, note: ARCHIVED_NOTE });
  }
  const allShares = Array.from({ length: 60 }, (_, index) => ({
    ...ARCHIVED_SHARE,
    allocation_id: `alh-${index + 1}`,
  }));
  return jsonResponse({
    run,
    allocations: allShares.slice(offset, offset + limit),
    total: allShares.length,
    limit,
    offset,
    note: ARCHIVED_NOTE,
  });
}

function installFetch(tracesTotal = TRACES.total) {
  reports = [];
  archivedMode = 'ok';
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    const path = url.pathname;
    const method = init?.method ?? 'GET';
    if (path === '/api/v1/health') return jsonResponse(HEALTH);
    if (path === '/api/v1/overview') return jsonResponse(OVERVIEW);
    if (path === '/api/v1/services') return jsonResponse(SERVICES);
    if (path === '/api/v1/correlation/summary') return jsonResponse(CORRELATION);
    if (path === '/api/v1/traces') {
      return jsonResponse({
        ...TRACES,
        total: tracesTotal,
        limit: Number(url.searchParams.get('limit') ?? TRACES.limit),
        offset: Number(url.searchParams.get('offset') ?? TRACES.offset),
      });
    }
    if (path === `/api/v1/traces/${'a'.repeat(32)}`) return jsonResponse(traceDetail());
    if (path === '/api/v1/measurements') return jsonResponse(MEASUREMENTS);
    if (path === '/api/v1/measurements/obs-1') return jsonResponse(OBSERVATION);
    if (path === '/api/v1/adapters') return jsonResponse(ADAPTERS);
    if (path === '/api/v1/allocation-policies') return jsonResponse(POLICIES);
    if (path === '/api/v1/allocations/by-service') return jsonResponse(breakdownFor(url));
    if (path === '/api/v1/allocations/runs') {
      if (archivedMode === 'pending') return new Promise<Response>(() => {});
      if (archivedMode === 'unauthorized') return jsonResponse({ detail: 'authentication required' }, 401);
      if (archivedMode === 'fail') return jsonResponse({ detail: 'runs store unavailable' }, 500, { 'X-Request-ID': 'req-runs' });
      if (archivedMode === 'empty') return jsonResponse({ runs: [], total: 0 });
      return jsonResponse({ runs: [ARCHIVED_RUN, EMPTY_HISTORY_RUN, NO_ALLOCATIONS_RUN], total: 3 });
    }
    if (path.startsWith('/api/v1/allocations/runs/')) return archivedRunDetail(url, path);
    if (path === '/api/v1/fetch/kepler' && method === 'POST') {
      const body = JSON.parse(String(init?.body ?? '{}')) as { url?: string };
      if (String(body.url ?? '').includes('unreachable')) {
        return jsonResponse({ detail: 'Prometheus endpoint returned HTTP 500' }, 502);
      }
      return jsonResponse(KEPLER_RESULT);
    }
    if (path === '/api/v1/fetch/scaphandre' && method === 'POST') {
      const body = JSON.parse(String(init?.body ?? '{}')) as { url?: string };
      if (String(body.url ?? '').includes('unreachable')) {
        return jsonResponse({ detail: 'Prometheus endpoint returned HTTP 500' }, 502);
      }
      return jsonResponse(SCAPHANDRE_RESULT);
    }
    if (path === '/api/v1/sci/reports') return jsonResponse({ reports, total: reports.length, limit: 30, offset: 0 } satisfies SCIReportsResponse);
    if (path === '/api/v1/sci/calculate' && method === 'POST') {
      const report = buildReport(JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>);
      report.report_id = `rep-test-${reports.length + 1}`;
      reports = [report, ...reports];
      return jsonResponse(report);
    }
    if (path === '/api/v1/allocations/run' && method === 'POST') {
      const body = JSON.parse(String(init?.body ?? '{}')) as { policy?: string };
      return jsonResponse({
        run: {
          run_id: 'run-new',
          policy: body.policy ?? POLICIES.default,
          conservation_ratio: 1,
          created_at: '2026-12-27T00:00:00Z',
        },
        records_stored: 1,
      });
    }
    return jsonResponse({ detail: `Unhandled mock route ${method} ${path}` }, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function renderAt(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

beforeEach(() => {
  setAuthToken('');
  installFetch();
});

afterEach(() => {
  setAuthToken('');
  vi.unstubAllGlobals();
  window.location.hash = '';
});

describe('Overview', () => {
  it('shows the request id of the overview API failure in the alert', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) === '/api/v1/health') return jsonResponse(HEALTH);
      return jsonResponse({ detail: 'Overview failed' }, 503, { 'X-Request-ID': 'req-overview' });
    }));
    renderAt('#/overview');
    expect(await screen.findByRole('alert')).toHaveTextContent('Overview failed');
    expect(screen.getByRole('alert')).toHaveTextContent('Request ID: req-overview');
  });

  it('shows the synthetic banner and stored totals', async () => {
    renderAt('#/overview');
    expect((await screen.findAllByText(/This ledger contains synthetic demo data/i)).length).toBeGreaterThan(0);
    expect(await screen.findByRole('heading', { name: 'The evidence ledger.' })).toBeInTheDocument();
    expect((await screen.findAllByText('synthetic.fixture')).length).toBeGreaterThan(0);
    expect(screen.getByText('400 J · 1 obs')).toBeInTheDocument();
  });
});

describe('Services page', () => {
  it('renders correlation coverage and the service ledger', async () => {
    renderAt('#/services');
    expect(await screen.findByRole('heading', { name: 'Services under the lens.' })).toBeInTheDocument();
    expect(await screen.findByText('Correlation coverage')).toBeInTheDocument();
    expect((await screen.findAllByText('storefront')).length).toBeGreaterThan(0);
    expect(screen.getAllByText('container_id').length).toBeGreaterThan(0);
    expect(screen.getAllByText('400 J').length).toBeGreaterThan(0);
  });

  it('shows the per-service, multi-policy, multi-window breakdown without combining policies', async () => {
    renderAt('#/services');
    expect(await screen.findByRole('heading', { name: 'Allocation by service and window' })).toBeInTheDocument();
    expect(await screen.findByText('Mixed policies')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Totals by policy · never combined' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Services under concurrent-equal-share/v1' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Services under cpu-time-weighted/v1' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Unattributed energy · held at the observation level' })).toBeInTheDocument();
    expect(screen.getByText(/observation was skipped/)).toBeInTheDocument();
    expect(screen.getAllByText('incomplete').length).toBeGreaterThan(0);
    expect(screen.getAllByText('30 J').length).toBeGreaterThanOrEqual(1);
  });

  it('applies breakdown filters and rejects an inverted window before calling the API', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt('#/services');
    await screen.findByRole('heading', { name: 'Allocation by service and window' });
    await screen.findByRole('heading', { name: 'Totals by policy · never combined' });

    fireEvent.change(screen.getByLabelText(/Window start/), { target: { value: '2026-03-01T12:10' } });
    fireEvent.change(screen.getByLabelText(/Window end/), { target: { value: '2026-03-01T12:00' } });
    await user.click(screen.getByRole('button', { name: 'Apply filters' }));
    expect(await screen.findByText('The window end must be later than the window start.')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Window start/), { target: { value: '2026-03-01T12:00' } });
    fireEvent.change(screen.getByLabelText(/Window end/), { target: { value: '2026-03-01T12:10' } });
    await user.selectOptions(screen.getByLabelText('Policy'), 'cpu-time-weighted/v1');
    await user.click(screen.getByRole('button', { name: 'Apply filters' }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input]) =>
        String(input).startsWith('/api/v1/allocations/by-service?'),
      );
      const query = new URL(String(call?.[0]), 'http://localhost').searchParams;
      expect(query.get('policy')).toBe('cpu-time-weighted/v1');
      expect(query.get('start')).toBe('2026-03-01T12:00:00.000Z');
      expect(query.get('end')).toBe('2026-03-01T12:10:00.000Z');
    });
    expect(await screen.findByText('Scope: observations overlapping 2026-03-01 12:00Z → 2026-03-01 12:10Z (full observation windows kept) · policy cpu-time-weighted/v1.')).toBeInTheDocument();
  });
});

describe('Archived allocation runs (#14)', () => {
  it('shows a loading state while the runs list is pending', async () => {
    archivedMode = 'pending';
    renderAt('#/services');
    expect(await screen.findByRole('heading', { name: 'Archived allocation runs' })).toBeInTheDocument();
    expect(await screen.findByText('Loading archived allocation runs…')).toBeInTheDocument();
  });

  it('shows an empty state when no run is archived', async () => {
    archivedMode = 'empty';
    renderAt('#/services');
    expect(await screen.findByText('No archived allocation runs')).toBeInTheDocument();
  });

  it('opens the newest run with provenance, parameters, warnings and run-stored totals', async () => {
    renderAt('#/services');
    expect(await screen.findByRole('heading', { name: 'Archived allocation runs' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Run record · alr-archived-1' })).toBeInTheDocument();
    expect(screen.getByText(/created 2026-03-01 12:05:00Z/)).toBeInTheDocument();
    expect(screen.getByText(/observation window 2026-03-01 12:00:00Z → 2026-03-01 12:00:30Z/)).toBeInTheDocument();
    const chips = screen.getByLabelText('Policy parameters');
    expect(within(chips).getByText('cpu_time_attribute')).toBeInTheDocument();
    expect(within(chips).getByText('= tracecarbon.cpu_time_ms')).toBeInTheDocument();
    expect(within(chips).getByText('weight_unit')).toBeInTheDocument();
    expect(screen.getByText('One observation had no eligible spans in the window.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Run-stored totals · this run only' })).toBeInTheDocument();
    expect(screen.getAllByText('30 J').length).toBeGreaterThanOrEqual(2);
    expect(within(screen.getByRole('group', { name: 'Run-stored totals' })).getByText('0.5')).toBeInTheDocument();
    expect(screen.getByText(/Stored on the run record at run time/)).toBeInTheDocument();
    expect(screen.getAllByText(/never added to/i).length).toBeGreaterThan(0);
    expect(within(screen.getByLabelText('Archived run')).getAllByRole('option')).toHaveLength(3);
  });

  it('lists archived shares as surviving history with pagination', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt('#/services');
    expect(await screen.findByRole('heading', { name: 'Archived per-span shares · surviving history only' })).toBeInTheDocument();
    expect(screen.getByText(/stored with this run when it was created/i)).toBeInTheDocument();
    const pager = screen.getByRole('navigation', { name: 'Pagination' });
    expect(pager).toHaveTextContent('Records 1–50 of 60');
    expect(screen.getAllByText('storefront').length).toBeGreaterThan(0);
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() =>
      expect(screen.getByRole('navigation', { name: 'Pagination' })).toHaveTextContent('Records 51–60 of 60'),
    );
    const detailCalls = fetchMock.mock.calls
      .map(([input]) => String(input))
      .filter((url) => url.startsWith('/api/v1/allocations/runs/alr-archived-1'));
    expect(detailCalls.some((url) => url.includes('limit=50') && url.includes('offset=50'))).toBe(true);
  });

  it('keeps a run with missing archived history visible and does not render it as zero', async () => {
    const user = userEvent.setup();
    renderAt('#/services');
    const select = await screen.findByLabelText('Archived run');
    await user.selectOptions(select, 'alr-no-history');
    expect(await screen.findByRole('heading', { name: 'Run record · alr-no-history' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Run-stored totals · this run only' })).toBeInTheDocument();
    expect(screen.getByText('Missing archived history')).toBeInTheDocument();
    expect(screen.getByText(/not a zero result/)).toBeInTheDocument();
    expect(screen.getByText(/spans were allocated.*no archived per-span shares/i)).toBeInTheDocument();
    expect(within(screen.getByRole('group', { name: 'Run-stored totals' })).getAllByText('30 J')).toHaveLength(2);
    expect(screen.queryByRole('heading', { name: 'Archived per-span shares · surviving history only' })).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Archived per-span shares' })).not.toBeInTheDocument();
  });

  it('distinguishes a genuine no-allocation run from missing archive history', async () => {
    const user = userEvent.setup();
    renderAt('#/services');
    await user.selectOptions(await screen.findByLabelText('Archived run'), 'alr-no-allocations');
    expect(await screen.findByRole('heading', { name: 'Run record · alr-no-allocations' })).toBeInTheDocument();
    expect(screen.getByText('No per-span allocations')).toBeInTheDocument();
    expect(screen.getByText(/No spans were allocated in this run/)).toBeInTheDocument();
    expect(screen.queryByText('Missing archived history')).not.toBeInTheDocument();
    const totals = screen.getByRole('group', { name: 'Run-stored totals' });
    expect(within(totals).getByText('0 J')).toBeInTheDocument();
    expect(within(totals).getAllByText('60 J')).toHaveLength(2);
    expect(screen.queryByRole('group', { name: 'Archived per-span shares' })).not.toBeInTheDocument();
  });

  it('opens a run by manual ID and shows the 404 unknown-run state', async () => {
    const user = userEvent.setup();
    renderAt('#/services');
    const input = await screen.findByLabelText('Run ID');
    await user.click(screen.getByRole('button', { name: 'Open run' }));
    expect(await screen.findByText('Enter an allocation run ID to open.')).toBeInTheDocument();
    await user.type(input, 'alr_missing');
    await user.click(screen.getByRole('button', { name: 'Open run' }));
    expect(await screen.findByText('Unknown run')).toBeInTheDocument();
    expect(screen.getByText('Unknown allocation run. No archived run has that ID.')).toBeInTheDocument();
    await user.type(input, 'alr-no-history');
    await user.click(screen.getByRole('button', { name: 'Open run' }));
    expect(await screen.findByRole('heading', { name: 'Run record · alr-no-history' })).toBeInTheDocument();
    expect(screen.queryByText('Unknown run')).not.toBeInTheDocument();
  });

  it('shows the 401 token-required state', async () => {
    archivedMode = 'unauthorized';
    renderAt('#/services');
    expect(await screen.findByText('Token required')).toBeInTheDocument();
    expect(screen.getByText(/Enter the API token in the sidebar/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Run record · alr-archived-1' })).not.toBeInTheDocument();
  });

  it('shows a non-paginated API failure and recovers on retry', async () => {
    const user = userEvent.setup();
    archivedMode = 'fail';
    renderAt('#/services');
    expect(await screen.findByText('runs store unavailable')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Request ID: req-runs');
    expect(screen.queryByRole('heading', { name: 'Run record · alr-archived-1' })).not.toBeInTheDocument();
    archivedMode = 'ok';
    await user.click(screen.getByRole('button', { name: /Retry/ }));
    expect(await screen.findByRole('heading', { name: 'Run record · alr-archived-1' })).toBeInTheDocument();
    expect(screen.queryByText('req-runs')).not.toBeInTheDocument();
  });
});

describe('Traces page', () => {
  it('defaults to newest first without changing the unsorted request', async () => {
    const fetchMock = installFetch();
    renderAt('#/traces');
    await screen.findByText(/matching · newest first/);
    expect(screen.getByLabelText('Order')).toHaveValue('desc');
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/traces?limit=25&offset=0', expect.anything());
  });

  it('resets pagination when changing order and preserves sorting on subsequent navigation', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(60);
    renderAt('#/traces?service=storefront&status=ok&limit=25&offset=25');
    await screen.findByText(/matching · newest first/);

    await user.selectOptions(screen.getByLabelText('Order'), 'asc');
    await screen.findByText(/matching · oldest first/);
    const params = () => new URLSearchParams(window.location.hash.split('?')[1]);
    expect(params().get('order')).toBe('asc');
    expect(params().get('offset')).toBe('0');
    expect(params().get('service')).toBe('storefront');
    expect(params().get('status')).toBe('ok');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/traces?service=storefront&status=ok&limit=25&order=asc&offset=0',
      expect.anything(),
    );

    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(params().get('offset')).toBe('25'));
    await screen.findByText(/matching · oldest first/);
    expect(params().get('order')).toBe('asc');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/traces?service=storefront&status=ok&limit=25&order=asc&offset=25',
      expect.anything(),
    );

    await user.selectOptions(screen.getByLabelText('Status'), 'error');
    await waitFor(() => expect(params().get('status')).toBe('error'));
    await screen.findByText(/matching · oldest first/);
    expect(params().get('order')).toBe('asc');
    expect(params().get('offset')).toBe('0');
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/traces?service=storefront&status=error&limit=25&order=asc&offset=0',
      expect.anything(),
    );

    await user.selectOptions(screen.getByLabelText('Order'), 'desc');
    await screen.findByText(/matching · newest first/);
    expect(params().has('order')).toBe(false);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/traces?service=storefront&status=error&limit=25&offset=0',
      expect.anything(),
    );
  });

  it('restores sort on Back and Forward and clears it with the filters', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(60);
    renderAt('#/traces?service=storefront');
    await screen.findByText(/matching · newest first/);

    await user.selectOptions(screen.getByLabelText('Order'), 'asc');
    await screen.findByText(/matching · oldest first/);
    const sortedHash = window.location.hash;
    expect(sortedHash).toContain('order=asc');

    window.history.back();
    await screen.findByText(/matching · newest first/);
    expect(screen.getByLabelText('Order')).toHaveValue('desc');
    expect(window.location.hash).toBe('#/traces?service=storefront');

    window.history.forward();
    await screen.findByText(/matching · oldest first/);
    expect(screen.getByLabelText('Order')).toHaveValue('asc');
    expect(window.location.hash).toBe(sortedHash);

    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    await screen.findByText(/matching · newest first/);
    expect(window.location.hash).toBe('#/traces');
    expect(screen.getByLabelText('Order')).toHaveValue('desc');
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/traces?limit=25&offset=0', expect.anything());
  });

  it.each(['asc', 'desc', 'invalid'])('normalizes order from a shared URL: %s', async (order) => {
    const fetchMock = installFetch();
    renderAt(`#/traces?order=${order}`);
    const ascending = order === 'asc';
    await screen.findByText(ascending ? /matching · oldest first/ : /matching · newest first/);
    expect(screen.getByLabelText('Order')).toHaveValue(ascending ? 'asc' : 'desc');
    expect(fetchMock).toHaveBeenCalledWith(
      ascending ? '/api/v1/traces?limit=25&order=asc&offset=0' : '/api/v1/traces?limit=25&offset=0',
      expect.anything(),
    );
  });

  it('lists traces and opens the detail view on click', async () => {
    const user = userEvent.setup();
    renderAt('#/traces');
    const link = await screen.findByRole('link', { name: 'POST /checkout' });
    expect(screen.getByText('1 corr.')).toBeInTheDocument();
    expect(screen.getByText('1 unmat.')).toBeInTheDocument();
    await user.click(link);
    expect((await screen.findAllByRole('heading', { name: 'POST /checkout' })).length).toBeGreaterThan(0);
    expect(await screen.findByText(/Root service/i)).toBeInTheDocument();
  });
});

describe('Trace detail', () => {
  it('renders the waterfall, selection and allocation evidence', async () => {
    const user = userEvent.setup();
    renderAt(`#/traces/${'a'.repeat(32)}`);
    expect((await screen.findAllByRole('heading', { name: 'POST /checkout' })).length).toBeGreaterThan(0);
    const second = await screen.findByRole('button', { name: /charge card/ });
    await user.click(second);
    const detail = screen.getByRole('region', { name: 'Selected span detail' });
    expect(within(detail).getByRole('heading', { name: 'charge card' })).toBeInTheDocument();
    expect(within(detail).getByText('unmatched')).toBeInTheDocument();

    const rootButton = screen.getByRole('button', { name: /checkout/i });
    await user.click(rootButton);
    expect(within(detail).getByText('correlated')).toBeInTheDocument();
    expect(within(detail).getByText(/Equal share of 1000 J/)).toBeInTheDocument();
    expect(within(detail).getByText('Policy allocation, not a measurement.')).toBeInTheDocument();
  });

  it('runs the selected allocation policy and reports it in the result notice', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt(`#/traces/${'a'.repeat(32)}`);
    const select = await screen.findByLabelText('Allocation policy');
    await waitFor(() => expect(select).toBeEnabled());
    expect(select).toHaveValue('concurrent-equal-share/v1');
    expect(within(select).getByRole('option', { name: /Concurrent equal share · concurrent-equal-share\/v1/ })).toBeInTheDocument();
    await user.selectOptions(select, 'cpu-time-weighted/v1');
    await user.click(screen.getByRole('button', { name: 'Run allocation policy' }));
    expect(
      await screen.findByText(/Allocation run run-new \(cpu-time-weighted\/v1\) stored 1 shares; conservation ratio 1\./),
    ).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input]) => String(input) === '/api/v1/allocations/run');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ policy: 'cpu-time-weighted/v1' });
  });
});

describe('Measurements page', () => {
  it('lists observations and opens provenance detail with a derived scalar', async () => {
    const user = userEvent.setup();
    renderAt('#/measurements');
    expect(await screen.findByRole('heading', { name: 'What the sources actually reported.' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Stored observations' })).toBeInTheDocument();
    const toggle = await screen.findByRole('button', { name: 'synthetic.fixture' });
    await user.click(toggle);
    const detail = await screen.findByRole('region', { name: 'Observation detail' });
    expect(await within(detail).findByText('Window energy')).toBeInTheDocument();
    expect(within(detail).getByText('Derived scalar · computed, not reported')).toBeInTheDocument();
    expect(within(detail).getAllByText('Synthetic fixture').length).toBeGreaterThan(0);
    expect(within(detail).getByText('power × window duration')).toBeInTheDocument();
    expect(within(detail).getByRole('heading', { name: 'Coverage · same source, type and target' })).toBeInTheDocument();
    expect(within(detail).getByText('1 missing interval')).toBeInTheDocument();
    expect(within(detail).getByText(/300 s uncovered|uncovered/)).toBeInTheDocument();
    expect(within(detail).getByText('75.0%')).toBeInTheDocument();
    expect(within(detail).getByRole('heading', { name: 'Correlated traces · derived on demand' })).toBeInTheDocument();
    const traceLink = within(detail).getByRole('link', { name: 'POST /checkout' });
    expect(traceLink).toHaveAttribute('href', `#/traces/${'a'.repeat(32)}`);
    expect(within(detail).getByText(/1 more span is ambiguous/)).toBeInTheDocument();
  });

  it('moves focus to Close detail on open and closes on Escape while returning focus to the row', async () => {
    const user = userEvent.setup();
    renderAt('#/measurements');
    const toggle = await screen.findByRole('button', { name: 'synthetic.fixture' });
    await user.click(toggle);

    const detail = await screen.findByRole('region', { name: 'Observation detail' });
    const closeButton = await within(detail).findByRole('button', { name: 'Close detail' });
    await waitFor(() => expect(closeButton).toHaveFocus());

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('region', { name: 'Observation detail' })).not.toBeInTheDocument();
    expect(toggle).toHaveFocus();

    // Mouse click on the table row still opens the detail and restores focus on button close.
    const row = toggle.closest('tr');
    expect(row).not.toBeNull();
    await user.click(row!);
    const reopened = await screen.findByRole('region', { name: 'Observation detail' });
    const reopenedClose = await within(reopened).findByRole('button', { name: 'Close detail' });
    await waitFor(() => expect(reopenedClose).toHaveFocus());

    await user.click(reopenedClose);
    expect(screen.queryByRole('region', { name: 'Observation detail' })).not.toBeInTheDocument();
    expect(toggle).toHaveFocus();
  });

  it('sends the service query parameter and resets offset when changed', async () => {
    const user = userEvent.setup();
    renderAt('#/measurements?service=checkout&offset=25');
    const input = await screen.findByLabelText('Service');
    expect(input).toHaveValue('checkout');
    const urls = () => vi.mocked(fetch).mock.calls.map(([u]) => String(u));
    expect(urls().some((u) => u.includes('/api/v1/measurements?') && u.includes('service=checkout'))).toBe(true);
    await user.clear(input);
    await user.type(input, 'payments{Enter}');
    expect(window.location.hash).toContain('service=payments');
    expect(window.location.hash).not.toContain('offset=');
    await screen.findByRole('heading', { name: 'Stored observations' });
    expect(urls().some((u) => u.includes('/api/v1/measurements?') && u.includes('service=payments') && u.includes('offset=0'))).toBe(true);
  });

  it('sends host and container_id query parameters and resets offset when applied', async () => {
    const user = userEvent.setup();
    renderAt('#/measurements?host=host-a&container_id=ctr-a&offset=25');
    const hostInput = await screen.findByLabelText('Host');
    const containerInput = await screen.findByLabelText('Container ID');
    expect(hostInput).toHaveValue('host-a');
    expect(containerInput).toHaveValue('ctr-a');
    const urls = () => vi.mocked(fetch).mock.calls.map(([u]) => String(u));
    expect(
      urls().some(
        (u) =>
          u.includes('/api/v1/measurements?') &&
          u.includes('host=host-a') &&
          u.includes('container_id=ctr-a') &&
          u.includes('offset=25'),
      ),
    ).toBe(true);

    await user.clear(hostInput);
    await user.type(hostInput, 'host-b{Enter}');
    expect(window.location.hash).toContain('host=host-b');
    expect(window.location.hash).toContain('container_id=ctr-a');
    expect(window.location.hash).not.toContain('offset=');
    await screen.findByRole('heading', { name: 'Stored observations' });
    expect(
      urls().some(
        (u) =>
          u.includes('/api/v1/measurements?') &&
          u.includes('host=host-b') &&
          u.includes('container_id=ctr-a') &&
          u.includes('offset=0'),
      ),
    ).toBe(true);
  });
});

describe('SCI workspace', () => {
  it('refuses an incomplete calculation and produces a result for complete inputs', async () => {
    const user = userEvent.setup();
    renderAt('#/sci');
    expect(await screen.findByRole('heading', { name: 'Calculate, with every input on the record.' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Load missing-M example' }));
    await user.click(screen.getByRole('button', { name: 'Calculate and record SCI' }));
    expect(await screen.findByText('No SCI result produced')).toBeInTheDocument();
    expect(screen.getAllByText('Incomplete').length).toBeGreaterThan(0);
    expect(screen.getAllByText(/No result — incomplete/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole('button', { name: 'Load synthetic complete example' }));
    await user.click(screen.getByRole('button', { name: 'Calculate and record SCI' }));
    expect(await screen.findByText('Software Carbon Intensity · derived result')).toBeInTheDocument();
    expect(screen.getAllByText('0.25').length).toBeGreaterThan(0);
    expect(screen.getAllByText('gCO2e per checkout request').length).toBeGreaterThan(0);
    expect(screen.getByText(/does not constitute an ISO\/IEC 21031:2024 certification/)).toBeInTheDocument();
  });

  it('rejects submission without required declaration fields', async () => {
    const user = userEvent.setup();
    renderAt('#/sci');
    await screen.findByRole('heading', { name: 'Calculate, with every input on the record.' });
    await user.click(screen.getByRole('button', { name: 'Calculate and record SCI' }));
    expect(await screen.findByText('Functional unit count (R) must be a number greater than 0.')).toBeInTheDocument();
  });
});

describe('Integrations page', () => {
  it('separates available adapters from planned ones', async () => {
    renderAt('#/integrations');
    expect(await screen.findByRole('heading', { name: 'Bring your own evidence.' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'CodeCarbon CSV' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Scaphandre Prometheus' })).toBeInTheDocument();
    const gmt = screen.getByRole('article', { name: 'Green Metrics Tool runtime energy adapter' });
    expect(gmt).toHaveTextContent('Available');
    expect(gmt).toHaveTextContent('Container shares overlap the machine total.');
    expect(screen.getByRole('heading', { name: 'Spanergy post-processing' })).toBeInTheDocument();
    expect(screen.getByText('Planned')).toBeInTheDocument();
    expect(screen.getAllByText('Available').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('Modelled estimate, not a direct measurement.')).toBeInTheDocument();
    expect(screen.getByText('Per-process power is an estimated share.')).toBeInTheDocument();
    expect(screen.getByText('POST /v1/traces')).toBeInTheDocument();
  });

  it('validates and submits an explicit Kepler snapshot fetch', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt('#/integrations');
    const submit = await screen.findByRole('button', { name: 'Fetch and import snapshot' });
    await user.click(submit);
    expect(await screen.findByText('Enter the Prometheus-compatible base URL to query.')).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Prometheus-compatible base URL/), 'http://127.0.0.1:9090');
    fireEvent.change(screen.getByLabelText(/Query start/), { target: { value: '2026-03-01T12:00' } });
    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:00' } });
    await user.click(submit);
    expect(await screen.findByText('The query end must be later than the query start.')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input) === '/api/v1/fetch/kepler')).toBe(false);

    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:00:30' } });
    await user.type(screen.getByLabelText('Service name'), 'storefront');
    await user.click(submit);
    expect(
      await screen.findByText('Imported 3 observations from 2 series; 0 duplicates skipped.'),
    ).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input]) => String(input) === '/api/v1/fetch/kepler');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      url: 'http://127.0.0.1:9090',
      start: '2026-03-01T12:00:00.000Z',
      end: '2026-03-01T12:00:30.000Z',
      step: '15s',
      metric: 'kepler_container_cpu_joules_total',
      zone: 'package',
      timeout_seconds: 10,
      service: 'storefront',
    });
    expect(screen.getByText('http://127.0.0.1:9090/api/v1/query_range')).toBeInTheDocument();
    expect(screen.getByText('2 series · 5 samples · 0 non-finite skipped')).toBeInTheDocument();
  });

  it('shows an upstream Kepler fetch failure without treating it as a result', async () => {
    const user = userEvent.setup();
    renderAt('#/integrations');
    await user.type(await screen.findByLabelText(/Prometheus-compatible base URL/), 'http://unreachable:9090');
    fireEvent.change(screen.getByLabelText(/Query start/), { target: { value: '2026-03-01T12:00' } });
    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:01' } });
    await user.click(screen.getByRole('button', { name: 'Fetch and import snapshot' }));
    expect(await screen.findByText('Prometheus endpoint returned HTTP 500')).toBeInTheDocument();
    expect(screen.queryByText(/Imported/)).not.toBeInTheDocument();
  });

  it('switches to the Scaphandre form and submits one selected metric', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt('#/integrations');
    const sourceToggle = await screen.findByRole('group', { name: 'Prometheus snapshot source' });
    await user.click(within(sourceToggle).getByRole('button', { name: 'Scaphandre' }));
    expect(screen.getByRole('heading', { name: 'Fetch a Scaphandre snapshot' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Fetch a Kepler snapshot' })).not.toBeInTheDocument();

    const submit = screen.getByRole('button', { name: 'Fetch and import Scaphandre snapshot' });
    await user.click(submit);
    expect(await screen.findByText('Enter the Prometheus-compatible base URL to query.')).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Prometheus-compatible base URL/), 'http://127.0.0.1:9090');
    fireEvent.change(screen.getByLabelText(/Query start/), { target: { value: '2026-03-01T12:00' } });
    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:00' } });
    await user.click(submit);
    expect(await screen.findByText('The query end must be later than the query start.')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input) === '/api/v1/fetch/scaphandre')).toBe(false);

    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:00:30' } });
    await user.type(screen.getByLabelText('Host name'), 'demo-host');
    await user.type(screen.getByLabelText('Service name'), 'checkout');
    await user.click(submit);
    expect(
      await screen.findByText('Imported 2 observations from 1 series; 0 duplicates skipped.'),
    ).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input]) => String(input) === '/api/v1/fetch/scaphandre');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      url: 'http://127.0.0.1:9090',
      start: '2026-03-01T12:00:00.000Z',
      end: '2026-03-01T12:00:30.000Z',
      step: '15s',
      metric: 'scaph_host_power_microwatts',
      timeout_seconds: 10,
      host: 'demo-host',
      service: 'checkout',
    });
    expect(screen.getByText('http://127.0.0.1:9090/api/v1/query_range')).toBeInTheDocument();
    expect(screen.getByText('gauge')).toBeInTheDocument();
    expect(screen.getByText('1 series · 3 samples · 0 non-finite skipped')).toBeInTheDocument();
  });

  it('submits the selected process metric and surfaces a Scaphandre upstream failure', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    renderAt('#/integrations');
    const sourceToggle = await screen.findByRole('group', { name: 'Prometheus snapshot source' });
    await user.click(within(sourceToggle).getByRole('button', { name: 'Scaphandre' }));
    await user.type(screen.getByLabelText(/Prometheus-compatible base URL/), 'http://unreachable:9090');
    fireEvent.change(screen.getByLabelText(/Query start/), { target: { value: '2026-03-01T12:00' } });
    fireEvent.change(screen.getByLabelText(/Query end/), { target: { value: '2026-03-01T12:01' } });
    await user.selectOptions(
      screen.getByLabelText(/^Metric/),
      'scaph_process_power_consumption_microwatts',
    );
    await user.click(screen.getByRole('button', { name: 'Fetch and import Scaphandre snapshot' }));
    expect(await screen.findByText('Prometheus endpoint returned HTTP 500')).toBeInTheDocument();
    expect(screen.queryByText(/Imported/)).not.toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([input]) => String(input) === '/api/v1/fetch/scaphandre');
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      metric: 'scaph_process_power_consumption_microwatts',
    });
  });
});

describe('API token handling', () => {
  it('attaches the bearer token to API requests and refetches when it changes', async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch();
    const token = 'a'.repeat(24);
    setAuthToken(token);
    renderAt('#/overview');
    await screen.findByRole('heading', { name: 'The evidence ledger.' });
    const first = fetchMock.mock.calls.find(([input]) => String(input) === '/api/v1/overview');
    expect((first?.[1]?.headers as Record<string, string>).Authorization).toBe(`Bearer ${token}`);
    expect(screen.queryByText(token)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Forget' }));
    await waitFor(() => {
      const overviewCalls = fetchMock.mock.calls.filter(([input]) => String(input) === '/api/v1/overview');
      expect(overviewCalls.length).toBeGreaterThan(1);
      expect((overviewCalls.at(-1)?.[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
    });
    expect(screen.getByText('not set')).toBeInTheDocument();
  });

  it('validates the token length before saving', async () => {
    const user = userEvent.setup();
    renderAt('#/overview');
    await screen.findByRole('heading', { name: 'The evidence ledger.' });
    await user.type(screen.getByLabelText('API token'), 'too-short');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Enter the API token (at least 16 characters).')).toBeInTheDocument();
    expect(screen.getByText('not set')).toBeInTheDocument();
  });

  it('prompts for a token after a 401 response and recovers once a valid token is saved', async () => {
    const token = 'b'.repeat(24);
    const base = installFetch();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const headers = (init?.headers ?? {}) as Record<string, string>;
        if (headers.Authorization !== `Bearer ${token}`) {
          return jsonResponse({ detail: 'authentication required' }, 401);
        }
        return base(input, init);
      }),
    );
    const user = userEvent.setup();
    renderAt('#/overview');
    expect(await screen.findByText('API token required')).toBeInTheDocument();
    expect(screen.getByText('This API requires a token. Paste it above and save.')).toBeInTheDocument();
    expect(
      (await screen.findAllByText('Authentication required. Enter the API token in the sidebar.')).length,
    ).toBeGreaterThan(0);

    await user.type(screen.getByLabelText('API token'), token);
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Token saved for this tab.')).toBeInTheDocument();
    expect((await screen.findAllByText(/API v/)).length).toBeGreaterThan(0);
    expect(await screen.findByRole('heading', { name: 'The evidence ledger.' })).toBeInTheDocument();
    expect(screen.getByText('stored · this tab')).toBeInTheDocument();
  });
});

describe('Mobile navigation focus management (#48)', () => {
  it('moves focus into the sidebar on open and returns it to the menu button on Escape or scrim close', async () => {
    const user = userEvent.setup();
    renderAt('#/overview');
    const menuButton = await screen.findByRole('button', { name: 'Open navigation' });
    const sidebar = screen.getByRole('complementary', { name: 'Ledger navigation' });

    await user.click(menuButton);
    expect(menuButton).toHaveAttribute('aria-expanded', 'true');
    expect(sidebar).toHaveClass('is-open');
    expect(sidebar.contains(document.activeElement)).toBe(true);

    await user.keyboard('{Escape}');
    expect(sidebar).not.toHaveClass('is-open');
    expect(menuButton).toHaveAttribute('aria-expanded', 'false');
    expect(menuButton).toHaveFocus();

    await user.click(menuButton);
    expect(sidebar).toHaveClass('is-open');
    expect(sidebar.contains(document.activeElement)).toBe(true);

    const scrim = screen
      .getAllByRole('button', { name: 'Close navigation' })
      .find((el) => el.classList.contains('scrim'));
    expect(scrim).toBeDefined();
    await user.click(scrim!);
    expect(sidebar).not.toHaveClass('is-open');
    expect(menuButton).toHaveAttribute('aria-expanded', 'false');
    expect(menuButton).toHaveFocus();
  });

  it('does not move focus when Escape is pressed while the sidebar is closed', async () => {
    const user = userEvent.setup();
    renderAt('#/overview');
    await screen.findByRole('heading', { name: 'The evidence ledger.' });
    const menuButton = screen.getByRole('button', { name: 'Open navigation' });
    const skipLink = screen.getByRole('link', { name: 'Skip to ledger content' });
    skipLink.focus();

    await user.keyboard('{Escape}');
    expect(skipLink).toHaveFocus();
    expect(menuButton).not.toHaveFocus();
  });
});
