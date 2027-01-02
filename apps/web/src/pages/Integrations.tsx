import { useState, type FormEvent } from 'react';
import { apiSend, errorMessage } from '../api';
import type {
  AdaptersResponse,
  AdapterInfo,
  KeplerFetchResponse,
  ScaphandreFetchResponse,
} from '../types';
import { PageHead } from '../components/PageHead';
import { Badge, CodeBlock, ErrorNotice, Icon, Loading, Notice, Panel } from '../components/ui';
import { fmtNumber, formatDateTime, fromUtcInput } from '../format';
import { useApi } from '../hooks/useApi';

const KEPLER_DEFAULTS = {
  url: '',
  start: '',
  end: '',
  step: '15s',
  metric: 'kepler_container_cpu_joules_total',
  zone: 'package',
  timeout_seconds: '10',
  service: '',
  host: '',
  host_id: '',
  container_id: '',
  container_name: '',
  pod: '',
  namespace: '',
  source_version: '',
};

type KeplerForm = typeof KEPLER_DEFAULTS;
type KeplerIdentityKey =
  | 'service'
  | 'host'
  | 'host_id'
  | 'container_id'
  | 'container_name'
  | 'pod'
  | 'namespace'
  | 'source_version';

const FETCH_IDENTITY_FIELDS: Array<{ key: KeplerIdentityKey; label: string; placeholder: string }> = [
  { key: 'service', label: 'Service name', placeholder: 'e.g. storefront' },
  { key: 'host', label: 'Host name', placeholder: 'e.g. demo-host' },
  { key: 'host_id', label: 'Host id', placeholder: 'e.g. host-01' },
  { key: 'container_id', label: 'Container id', placeholder: 'e.g. ctr-storefront-01' },
  { key: 'container_name', label: 'Container name', placeholder: 'e.g. storefront' },
  { key: 'pod', label: 'Kubernetes pod name', placeholder: 'e.g. storefront-7d9c' },
  { key: 'namespace', label: 'Kubernetes namespace', placeholder: 'e.g. shop' },
  { key: 'source_version', label: 'Source version', placeholder: 'e.g. 0.10.2' },
];

function KeplerFetchPanel() {
  const [form, setForm] = useState<KeplerForm>(KEPLER_DEFAULTS);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<KeplerFetchResponse | null>(null);

  const set = (key: keyof KeplerForm, value: string) => setForm((prev) => ({ ...prev, [key]: value }));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const url = form.url.trim();
    const start = fromUtcInput(form.start);
    const end = fromUtcInput(form.end);
    const step = form.step.trim();
    const metric = form.metric.trim();
    const zone = form.zone.trim();
    const timeout = Number(form.timeout_seconds);
    if (!url) {
      setError('Enter the Prometheus-compatible base URL to query.');
      return;
    }
    if (!start || !end) {
      setError('Enter both a query start and a query end.');
      return;
    }
    if (new Date(end).getTime() <= new Date(start).getTime()) {
      setError('The query end must be later than the query start.');
      return;
    }
    if (!step) {
      setError('Enter a query step such as 15s or 1m.');
      return;
    }
    if (!metric) {
      setError('Enter the Kepler Prometheus metric to query.');
      return;
    }
    if (!zone) {
      setError('Enter the Kepler zone label to select.');
      return;
    }
    if (!Number.isFinite(timeout) || timeout <= 0 || timeout > 60) {
      setError('Timeout must be greater than 0 and at most 60 seconds.');
      return;
    }
    const payload: Record<string, unknown> = {
      url,
      start,
      end,
      step,
      metric,
      zone,
      timeout_seconds: timeout,
    };
    for (const field of FETCH_IDENTITY_FIELDS) {
      const value = form[field.key].trim();
      if (value) payload[field.key] = value;
    }
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const response = await apiSend<KeplerFetchResponse>('/api/v1/fetch/kepler', { json: payload });
      setResult(response);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Panel
      title="Fetch a Kepler snapshot"
      eyebrow="Explicit one-shot Prometheus query"
      description="Each explicit fetch sends one bounded PromQL range query to the Prometheus-compatible URL you name, turns the returned samples into timestamped observations, and stores them with query provenance. This form queries one Kepler container energy counter for one RAPL zone. Nothing is polled in the background."
    >
      <form className="stack" onSubmit={onSubmit} noValidate aria-label="Fetch Kepler snapshot">
        <div className="form-grid">
          <div className="field span-2">
            <label className="field-label" htmlFor="kepler-url">
              Prometheus-compatible base URL <span className="opt">required</span>
            </label>
            <input
              id="kepler-url"
              className="input is-mono"
              type="url"
              inputMode="url"
              maxLength={2048}
              placeholder="http://127.0.0.1:9090"
              value={form.url}
              onChange={(event) => set('url', event.target.value)}
            />
            <p className="field-hint">
              http or https only; embedded credentials are rejected. The query goes to{' '}
              <span className="mono">/api/v1/query_range</span> on that origin.
            </p>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="kepler-start">
              Query start <span className="opt">UTC · required</span>
            </label>
            <input
              id="kepler-start"
              className="input"
              type="datetime-local"
              value={form.start}
              onChange={(event) => set('start', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="kepler-end">
              Query end <span className="opt">UTC · required</span>
            </label>
            <input
              id="kepler-end"
              className="input"
              type="datetime-local"
              value={form.end}
              onChange={(event) => set('end', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="kepler-step">
              Step <span className="opt">required</span>
            </label>
            <input
              id="kepler-step"
              className="input is-mono"
              type="text"
              maxLength={32}
              placeholder="15s"
              value={form.step}
              onChange={(event) => set('step', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="kepler-timeout">
              Timeout <span className="opt">seconds · max 60</span>
            </label>
            <input
              id="kepler-timeout"
              className="input"
              type="number"
              min={0.1}
              max={60}
              step="any"
              value={form.timeout_seconds}
              onChange={(event) => set('timeout_seconds', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="kepler-zone">
              Kepler zone label <span className="opt">required</span>
            </label>
            <input
              id="kepler-zone"
              className="input is-mono"
              type="text"
              maxLength={256}
              value={form.zone}
              onChange={(event) => set('zone', event.target.value)}
            />
          </div>
          <div className="field span-2">
            <label className="field-label" htmlFor="kepler-metric">
              Metric <span className="opt">required</span>
            </label>
            <input
              id="kepler-metric"
              className="input is-mono"
              type="text"
              maxLength={256}
              value={form.metric}
              onChange={(event) => set('metric', event.target.value)}
            />
          </div>
        </div>

        <details className="breakdown-details">
          <summary>Target identity for the imported observations (optional)</summary>
          <p className="field-hint" style={{ marginTop: 8 }}>
            Match the identity to your spans so correlation can join them: container id beats pod name, pod name beats
            host, and host beats service name. Without any label the observations are stored with only the Kepler metric
            as target.
          </p>
          <div className="form-grid" style={{ marginTop: 12 }}>
            {FETCH_IDENTITY_FIELDS.map((field) => (
              <div className="field" key={field.key}>
                <label className="field-label" htmlFor={`kepler-${field.key}`}>
                  {field.label}
                </label>
                <input
                  id={`kepler-${field.key}`}
                  className="input"
                  type="text"
                  placeholder={field.placeholder}
                  value={form[field.key]}
                  onChange={(event) => set(field.key, event.target.value)}
                />
              </div>
            ))}
          </div>
        </details>

        <div className="row">
          <button type="submit" className="btn is-primary" disabled={submitting}>
            {submitting ? 'Querying Prometheus…' : 'Fetch and import snapshot'}
          </button>
          <span className="field-hint" style={{ margin: 0 }}>
            Identity and evidence class come from the Kepler adapter; results are labelled measured only where the
            adapter can justify it, and never upgraded by TraceCarbon.
          </span>
        </div>

        {error && (
          <Notice tone="danger" tag="Fetch failed">
            {error}
          </Notice>
        )}

        {result && (
          <div className="stack" aria-label="Kepler fetch result">
            <Notice tone="ok" tag="Fetched">
              Imported {fmtNumber(result.import.inserted)} observation{result.import.inserted === 1 ? '' : 's'} from{' '}
              {fmtNumber(result.fetch.series)} series; {fmtNumber(result.import.duplicates_skipped)} duplicates skipped.
            </Notice>
            <div className="table-wrap" tabIndex={0} role="group" aria-label="Kepler fetch summary">
              <table className="table is-compact">
                <caption className="sr-only">Kepler fetch summary</caption>
                <tbody>
                  <tr>
                    <th scope="row">Query URL</th>
                    <td className="mono" style={{ fontSize: 12, overflowWrap: 'anywhere' }}>{result.fetch.query_url}</td>
                  </tr>
                  <tr>
                    <th scope="row">PromQL</th>
                    <td className="mono" style={{ fontSize: 12, overflowWrap: 'anywhere' }}>{result.fetch.promql}</td>
                  </tr>
                  <tr>
                    <th scope="row">Query window</th>
                    <td className="num">
                      {formatDateTime(result.fetch.query_start, true)} → {formatDateTime(result.fetch.query_end, true)} · step{' '}
                      <span className="mono">{result.fetch.query_step}</span>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Samples</th>
                    <td className="num">
                      {fmtNumber(result.fetch.series)} series · {fmtNumber(result.fetch.samples)} samples ·{' '}
                      {fmtNumber(result.fetch.skipped_non_finite)} non-finite skipped
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Import</th>
                    <td>
                      inserted {fmtNumber(result.import.inserted)} · duplicates skipped{' '}
                      {fmtNumber(result.import.duplicates_skipped)} · parsed {fmtNumber(result.import.total_parsed)} ·{' '}
                      {result.import.evidence_classes.length > 0 ? result.import.evidence_classes.join(', ') : 'no evidence class'}
                      {result.import.synthetic ? ' · synthetic' : ''}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}
      </form>
    </Panel>
  );
}

const SCAPHANDRE_DEFAULTS = {
  url: '',
  start: '',
  end: '',
  step: '15s',
  metric: 'scaph_host_power_microwatts',
  timeout_seconds: '10',
  service: '',
  host: '',
  host_id: '',
  container_id: '',
  container_name: '',
  pod: '',
  namespace: '',
  source_version: '',
};

type ScaphandreForm = typeof SCAPHANDRE_DEFAULTS;

const SCAPHANDRE_METRICS: Array<{ value: string; label: string }> = [
  { value: 'scaph_host_power_microwatts', label: 'Host power (scaph_host_power_microwatts) — measured platform telemetry (gauge)' },
  { value: 'scaph_host_energy_microjoules', label: 'Host energy counter (scaph_host_energy_microjoules) — measured hardware counter (counter)' },
  {
    value: 'scaph_process_power_consumption_microwatts',
    label: 'Process power (scaph_process_power_consumption_microwatts) — estimated modelled share (gauge)',
  },
];

function ScaphandreFetchPanel() {
  const [form, setForm] = useState<ScaphandreForm>(SCAPHANDRE_DEFAULTS);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ScaphandreFetchResponse | null>(null);

  const set = (key: keyof ScaphandreForm, value: string) => setForm((prev) => ({ ...prev, [key]: value }));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const url = form.url.trim();
    const start = fromUtcInput(form.start);
    const end = fromUtcInput(form.end);
    const step = form.step.trim();
    const metric = form.metric.trim();
    const timeout = Number(form.timeout_seconds);
    if (!url) {
      setError('Enter the Prometheus-compatible base URL to query.');
      return;
    }
    if (!start || !end) {
      setError('Enter both a query start and a query end.');
      return;
    }
    if (new Date(end).getTime() <= new Date(start).getTime()) {
      setError('The query end must be later than the query start.');
      return;
    }
    if (!step) {
      setError('Enter a query step such as 15s or 1m.');
      return;
    }
    if (!SCAPHANDRE_METRICS.some((item) => item.value === metric)) {
      setError('Choose one supported Scaphandre metric.');
      return;
    }
    if (!Number.isFinite(timeout) || timeout <= 0 || timeout > 60) {
      setError('Timeout must be greater than 0 and at most 60 seconds.');
      return;
    }
    const payload: Record<string, unknown> = {
      url,
      start,
      end,
      step,
      metric,
      timeout_seconds: timeout,
    };
    for (const field of FETCH_IDENTITY_FIELDS) {
      const value = form[field.key].trim();
      if (value) payload[field.key] = value;
    }
    setSubmitting(true);
    setError(null);
    setResult(null);
    try {
      const response = await apiSend<ScaphandreFetchResponse>('/api/v1/fetch/scaphandre', { json: payload });
      setResult(response);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Panel
      title="Fetch a Scaphandre snapshot"
      eyebrow="Explicit one-shot Prometheus query"
      description="Sends one bounded PromQL range query for the single Scaphandre metric you choose, renders a timestamped snapshot with the correct gauge or counter type, and imports it through the same pure Scaphandre adapter as a saved file. Samples must already be stored in Prometheus with timestamps; nothing is polled in the background."
    >
      <form className="stack" onSubmit={onSubmit} noValidate aria-label="Fetch Scaphandre snapshot">
        <div className="form-grid">
          <div className="field span-2">
            <label className="field-label" htmlFor="scaph-url">
              Prometheus-compatible base URL <span className="opt">required</span>
            </label>
            <input
              id="scaph-url"
              className="input is-mono"
              type="url"
              inputMode="url"
              maxLength={2048}
              placeholder="http://127.0.0.1:9090"
              value={form.url}
              onChange={(event) => set('url', event.target.value)}
            />
            <p className="field-hint">
              http or https only; embedded credentials are rejected. The query goes to{' '}
              <span className="mono">/api/v1/query_range</span> on that origin.
            </p>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="scaph-start">
              Query start <span className="opt">UTC · required</span>
            </label>
            <input
              id="scaph-start"
              className="input"
              type="datetime-local"
              value={form.start}
              onChange={(event) => set('start', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="scaph-end">
              Query end <span className="opt">UTC · required</span>
            </label>
            <input
              id="scaph-end"
              className="input"
              type="datetime-local"
              value={form.end}
              onChange={(event) => set('end', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="scaph-step">
              Step <span className="opt">required</span>
            </label>
            <input
              id="scaph-step"
              className="input is-mono"
              type="text"
              maxLength={32}
              placeholder="15s"
              value={form.step}
              onChange={(event) => set('step', event.target.value)}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="scaph-timeout">
              Timeout <span className="opt">seconds · max 60</span>
            </label>
            <input
              id="scaph-timeout"
              className="input"
              type="number"
              min={0.1}
              max={60}
              step="any"
              value={form.timeout_seconds}
              onChange={(event) => set('timeout_seconds', event.target.value)}
            />
          </div>
          <div className="field span-2">
            <label className="field-label" htmlFor="scaph-metric">
              Metric <span className="opt">required · one metric per fetch</span>
            </label>
            <select
              id="scaph-metric"
              className="input is-mono"
              value={form.metric}
              onChange={(event) => set('metric', event.target.value)}
            >
              {SCAPHANDRE_METRICS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            <p className="field-hint">
              Host power and host energy are platform telemetry; per-process power is an estimated share modelled by
              Scaphandre, and TraceCarbon keeps it labelled estimated.
            </p>
          </div>
        </div>

        <details className="breakdown-details">
          <summary>Target identity for the imported observations (optional)</summary>
          <p className="field-hint" style={{ marginTop: 8 }}>
            Host metrics need a host identity (host name or host id) because the series labels carry none; process
            metrics can use pid/exe/container labels from Scaphandre. Explicit values here override label-derived
            identity so correlation can join spans.
          </p>
          <div className="form-grid" style={{ marginTop: 12 }}>
            {FETCH_IDENTITY_FIELDS.map((field) => (
              <div className="field" key={field.key}>
                <label className="field-label" htmlFor={`scaph-${field.key}`}>
                  {field.label}
                </label>
                <input
                  id={`scaph-${field.key}`}
                  className="input"
                  type="text"
                  placeholder={field.placeholder}
                  value={form[field.key]}
                  onChange={(event) => set(field.key, event.target.value)}
                />
              </div>
            ))}
          </div>
        </details>

        <div className="row">
          <button type="submit" className="btn is-primary" disabled={submitting}>
            {submitting ? 'Querying Prometheus…' : 'Fetch and import Scaphandre snapshot'}
          </button>
          <span className="field-hint" style={{ margin: 0 }}>
            Fetched samples go through the unchanged Scaphandre Prometheus adapter; nothing is upgraded to measured
            unless the metric is host telemetry.
          </span>
        </div>

        {error && (
          <Notice tone="danger" tag="Fetch failed">
            {error}
          </Notice>
        )}

        {result && (
          <div className="stack" aria-label="Scaphandre fetch result">
            <Notice tone="ok" tag="Fetched">
              Imported {fmtNumber(result.import.inserted)} observation{result.import.inserted === 1 ? '' : 's'} from{' '}
              {fmtNumber(result.fetch.series)} series; {fmtNumber(result.import.duplicates_skipped)} duplicates skipped.
            </Notice>
            <div className="table-wrap" tabIndex={0} role="group" aria-label="Scaphandre fetch summary">
              <table className="table is-compact">
                <caption className="sr-only">Scaphandre fetch summary</caption>
                <tbody>
                  <tr>
                    <th scope="row">Query URL</th>
                    <td className="mono" style={{ fontSize: 12, overflowWrap: 'anywhere' }}>
                      {result.fetch.query_url}
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">PromQL</th>
                    <td className="mono" style={{ fontSize: 12, overflowWrap: 'anywhere' }}>
                      {result.fetch.promql}
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Metric type</th>
                    <td className="mono">{result.fetch.metric_type}</td>
                  </tr>
                  <tr>
                    <th scope="row">Query window</th>
                    <td className="num">
                      {formatDateTime(result.fetch.query_start, true)} → {formatDateTime(result.fetch.query_end, true)}{' '}
                      · step <span className="mono">{result.fetch.query_step}</span>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Samples</th>
                    <td className="num">
                      {fmtNumber(result.fetch.series)} series · {fmtNumber(result.fetch.samples)} samples ·{' '}
                      {fmtNumber(result.fetch.skipped_non_finite)} non-finite skipped
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Import</th>
                    <td>
                      inserted {fmtNumber(result.import.inserted)} · duplicates skipped{' '}
                      {fmtNumber(result.import.duplicates_skipped)} · parsed {fmtNumber(result.import.total_parsed)} ·{' '}
                      {result.import.evidence_classes.length > 0
                        ? result.import.evidence_classes.join(', ')
                        : 'no evidence class'}
                      {result.import.synthetic ? ' · synthetic' : ''}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}
      </form>
    </Panel>
  );
}

type SnapshotSource = 'kepler' | 'scaphandre';

function SnapshotFetchPanel() {
  const [source, setSource] = useState<SnapshotSource>('kepler');
  return (
    <div className="stack">
      <div className="row" role="group" aria-label="Prometheus snapshot source">
        <button
          type="button"
          className={`btn${source === 'kepler' ? ' is-primary' : ''}`}
          aria-pressed={source === 'kepler'}
          onClick={() => setSource('kepler')}
        >
          Kepler
        </button>
        <button
          type="button"
          className={`btn${source === 'scaphandre' ? ' is-primary' : ''}`}
          aria-pressed={source === 'scaphandre'}
          onClick={() => setSource('scaphandre')}
        >
          Scaphandre
        </button>
        <span className="field-hint" style={{ margin: 0 }}>
          One explicit Prometheus range query per submission; the other form stays closed.
        </span>
      </div>
      {source === 'kepler' ? <KeplerFetchPanel /> : <ScaphandreFetchPanel />}
    </div>
  );
}

function AdapterCard({ adapter }: { adapter: AdapterInfo }) {
  const planned = adapter.status !== 'available';
  return (
    <article className={`adapter-card${planned ? ' is-planned' : ''}`} aria-label={`${adapter.name} adapter`}>
      <div className="adapter-top">
        <div>
          <h3 className="adapter-name">{adapter.name}</h3>
          <span className="adapter-id">{adapter.id}</span>
        </div>
        {planned ? <Badge tone="muted">Planned</Badge> : <Badge tone="ok">Available</Badge>}
      </div>

      <dl className="adapter-meta">
        <dt>Source</dt>
        <dd>{adapter.source}</dd>
        <dt>Checked</dt>
        <dd>{adapter.source_version_checked ?? 'not applicable'}</dd>
        <dt>Licence</dt>
        <dd>{adapter.license}</dd>
        {adapter.required_permissions.length > 0 && (
          <>
            <dt>Needs</dt>
            <dd>{adapter.required_permissions.join(', ')}</dd>
          </>
        )}
        {adapter.documentation_url && (
          <>
            <dt>Docs</dt>
            <dd>
              <a href={adapter.documentation_url} target="_blank" rel="noreferrer">
                Source documentation <Icon name="external" size={12} />
              </a>
            </dd>
          </>
        )}
      </dl>

      {planned ? (
        <p className="field-hint">
          Not implemented. Importing this id fails with an explicit error; the entry records intent only, so the registry
          does not overstate coverage.
        </p>
      ) : (
        <>
          {adapter.capabilities.length > 0 && (
            <div>
              <div className="adapter-block-label">Reads</div>
              <ul className="bullet-list is-accent">
                {adapter.capabilities.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}
          {adapter.limitations.length > 0 && (
            <div>
              <div className="adapter-block-label">Limits to keep in mind</div>
              <ul className="bullet-list">
                {adapter.limitations.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            </div>
          )}
          {adapter.sample_command && (
            <div>
              <div className="adapter-block-label">Example command</div>
              <CodeBlock code={adapter.sample_command} wrap copyLabel={`Copy example command for ${adapter.name}`} />
            </div>
          )}
        </>
      )}
    </article>
  );
}

export function IntegrationsPage() {
  const adapters = useApi<AdaptersResponse>('/api/v1/adapters');

  const available = adapters.data?.adapters.filter((a) => a.status === 'available') ?? [];
  const planned = adapters.data?.adapters.filter((a) => a.status !== 'available') ?? [];

  return (
    <>
      <PageHead
        eyebrow="Ledger 06 · Integrations"
        title="Bring your own evidence."
        lede="TraceCarbon integrates with the OpenTelemetry Collector and existing energy tools instead of replacing them. Import adapters are pure parsers from exported text to validated observations. The only network-calling features are the explicit, operator-triggered Kepler and Scaphandre snapshot fetches below — one bounded query per submission, nothing polls in the background."
        side={
          <>
            <a className="btn" href="/openapi.json" target="_blank" rel="noreferrer">
              OpenAPI JSON <Icon name="external" size={14} />
            </a>
            <a className="btn" href="/docs" target="_blank" rel="noreferrer">
              Swagger UI <Icon name="external" size={14} />
            </a>
          </>
        }
      />

      <div className="stack">
        <Notice tone="info" tag="Read this first">
          Every import adapter below reads a <strong>file or snapshot you already exported</strong>. TraceCarbon ships no
          daemon that reads hardware, no grid-intensity client, no embodied-emissions factor database and no analytics.
          The Kepler and Scaphandre fetch forms each send one HTTP query to a Prometheus-compatible endpoint you name for
          the single metric you select, and store only what the response contains. If a source is not listed as
          available, it is not implemented — planned entries exist so gaps are visible.
        </Notice>

        <section aria-labelledby="adapters-heading">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <div>
              <h2 id="adapters-heading" className="panel-title">
                Measurement adapters
              </h2>
              <p className="field-hint" style={{ marginTop: 4 }}>
                {adapters.data
                  ? `${available.length} available · ${planned.length} planned · imported observations are never upgraded by TraceCarbon`
                  : 'Loading registry…'}
              </p>
            </div>
          </div>

          {adapters.loading && !adapters.data && (
            <Panel>
              <Loading label="Loading adapters" />
            </Panel>
          )}
          {adapters.error && <ErrorNotice message={adapters.error} requestId={adapters.errorRequestId} onRetry={adapters.reload} />}
          {adapters.data && (
            <div className="stack">
              <div className="adapter-grid">
                {available.map((adapter) => (
                  <AdapterCard key={adapter.id} adapter={adapter} />
                ))}
              </div>
              {planned.length > 0 && (
                <div>
                  <h3 className="subhead" style={{ marginTop: 10 }}>
                    Planned · not implemented
                  </h3>
                  <div className="adapter-grid">
                    {planned.map((adapter) => (
                      <AdapterCard key={adapter.id} adapter={adapter} />
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        <SnapshotFetchPanel />

        <div className="grid grid-2">
          <Panel
            title="OTLP trace receiver"
            eyebrow="OpenTelemetry native"
            description="Point any OpenTelemetry SDK or Collector exporter at TraceCarbon. Spans are stored after the redaction policy; they are never treated as energy measurements."
          >
            <div className="stack">
              <dl className="def-list">
                <dt>Endpoint</dt>
                <dd className="mono" style={{ fontSize: 12.5 }}>POST /v1/traces</dd>
                <dt>Content types</dt>
                <dd className="mono" style={{ fontSize: 12.5 }}>application/x-protobuf · application/json</dd>
                <dt>Success</dt>
                <dd className="mono" style={{ fontSize: 12.5 }}>200 · ExportTraceServiceResponse / {'{"partialSuccess":{}}'}</dd>
                <dt>Malformed body</dt>
                <dd className="mono" style={{ fontSize: 12.5 }}>400 with a reason</dd>
              </dl>
              <div>
                <div className="adapter-block-label">SDK / Collector environment</div>
                <CodeBlock
                  code={'OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:8420\nOTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf\nOTEL_SERVICE_NAME=my-service'}
                  copyLabel="Copy OpenTelemetry environment variables"
                />
              </div>
              <div>
                <div className="adapter-block-label">Try the bundled JSON example</div>
                <CodeBlock
                  code={'curl -X POST http://127.0.0.1:8420/v1/traces \\\n  -H "Content-Type: application/json" \\\n  --data-binary "@examples/otlp/otlp_json_trace.json"'}
                  wrap
                  copyLabel="Copy OTLP curl example"
                />
              </div>
              <p className="field-hint">
                <span className="mono">examples/otlp/otlp_json_trace.json</span> contains an example trace with a{' '}
                <span className="mono">example.api_key</span> resource attribute that the redaction policy drops. Resource
                attributes are allow-listed by key; sensitive key patterns are always removed and long strings truncated at
                512 characters.
              </p>
            </div>
          </Panel>

          <Panel
            title="Collector and import paths"
            eyebrow="How data arrives"
            description="Two ingestion paths, both local to the API process."
          >
            <div className="stack">
              <div>
                <div className="adapter-block-label">OpenTelemetry Collector exporter</div>
                <CodeBlock
                  code={'exporters:\n  otlphttp/tracecarbon:\n    endpoint: http://tracecarbon:8420\n    tls:\n      insecure: true\n\nservice:\n  pipelines:\n    traces:\n      receivers: [otlp]\n      exporters: [otlphttp/tracecarbon]'}
                  wrap
                  copyLabel="Copy Collector exporter configuration"
                />
              </div>
              <div>
                <div className="adapter-block-label">Measurement snapshot upload</div>
                <CodeBlock
                  code={'curl -X POST http://127.0.0.1:8420/api/v1/import \\\n  -F adapter=codecarbon-csv \\\n  -F file=@examples/codecarbon/emissions.csv \\\n  -F host=demo-host -F container_id=ctr-storefront-01 \\\n  -F service=storefront'}
                  wrap
                  copyLabel="Copy import curl example"
                />
              </div>
              <div>
                <div className="adapter-block-label">Same import from the CLI</div>
                <CodeBlock
                  code={'tracecarbon import codecarbon-csv examples/codecarbon/emissions.csv \\\n  --db data/tracecarbon.db --host demo-host \\\n  --container-id ctr-storefront-01 --service storefront'}
                  wrap
                  copyLabel="Copy import CLI example"
                />
              </div>
              <p className="field-hint">
                Import bodies are capped by <span className="mono">TRACECARBON_MAX_IMPORT_BYTES</span> (default 25 MiB) in
                both the API and the CLI. Re-importing the same snapshot is idempotent: observation ids are deterministic
                and duplicates are skipped.
              </p>
            </div>
          </Panel>
        </div>

        <Notice tone="warn" tag="Not built in">
          There is no CodeCarbon, PowerJoular, Kepler, Scaphandre, Green Metrics Tool or Spanergy runtime dependency
          here — only format import from files or snapshots those tools produce, plus the explicit Kepler and Scaphandre
          queries above. GMT imports saved runtime statistics. Spanergy is still planned. No adapter
          authenticates to a cloud provider or reads live hardware counters; Scaphandre imports need timestamped
          Prometheus-stored samples because its own /metrics endpoint emits no timestamps, and Kepler or Scaphandre
          fetching requires a Prometheus server that already scrapes the tool.
        </Notice>
      </div>
    </>
  );
}
