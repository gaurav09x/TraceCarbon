import { useMemo, useState, type FormEvent } from 'react';
import { apiSend, errorMessage } from '../api';
import type { EvidenceClass, SCIInputValue, SCIReport, SCIReportsResponse, SCICalculationRequest } from '../types';
import { PageHead } from '../components/PageHead';
import {
  Badge,
  CopyButton,
  DefinitionList,
  EmptyState,
  ErrorNotice,
  EvidenceBadge,
  Icon,
  Loading,
  Notice,
  Panel,
} from '../components/ui';
import { fmtNumber, fmtSignificant, formatDateTime, fromUtcInput, shortId } from '../format';
import { useApi } from '../hooks/useApi';

const ENERGY_UNITS = ['J', 'kJ', 'MJ', 'Wh', 'kWh', 'MWh'];
const INTENSITY_UNITS = ['gCO2e/kWh', 'kgCO2e/kWh', 'gCO2e/Wh', 'kgCO2e/MWh', 'tCO2e/MWh'];
const EMBODIED_UNITS = ['mgCO2e', 'gCO2e', 'kgCO2e', 'tCO2e'];
const CLASSES: EvidenceClass[] = ['measured', 'estimated', 'allocated', 'synthetic'];

const CLASS_HINTS: Record<EvidenceClass, string> = {
  measured: 'A direct hardware or platform measurement of this boundary.',
  estimated: 'Modelled by a tool or derived from other quantities.',
  allocated: 'A share of a larger measured total assigned by policy.',
  synthetic: 'Generated fixture — demonstration only.',
};

type InputKey = 'energy' | 'carbon_intensity' | 'embodied';

interface FormState {
  boundary: string;
  functional_unit: string;
  r_value: string;
  period_start: string;
  period_end: string;
  energy_value: string;
  energy_unit: string;
  energy_source: string;
  energy_class: EvidenceClass;
  energy_note: string;
  carbon_intensity_value: string;
  carbon_intensity_unit: string;
  carbon_intensity_source: string;
  carbon_intensity_class: EvidenceClass;
  carbon_intensity_note: string;
  embodied_value: string;
  embodied_unit: string;
  embodied_source: string;
  embodied_class: EvidenceClass;
  embodied_note: string;
  assumptions: string;
  notes: string;
}

const EMPTY_FORM: FormState = {
  boundary: '',
  functional_unit: 'API request',
  r_value: '',
  period_start: '',
  period_end: '',
  energy_value: '',
  energy_unit: 'kWh',
  energy_source: '',
  energy_class: 'measured',
  energy_note: '',
  carbon_intensity_value: '',
  carbon_intensity_unit: 'gCO2e/kWh',
  carbon_intensity_source: '',
  carbon_intensity_class: 'measured',
  carbon_intensity_note: '',
  embodied_value: '',
  embodied_unit: 'gCO2e',
  embodied_source: '',
  embodied_class: 'estimated',
  embodied_note: '',
  assumptions: '',
  notes: '',
};

const PRESET_COMPLETE: FormState = {
  boundary: 'SYNTHETIC UI EXAMPLE — one storefront checkout path for one hour',
  functional_unit: 'checkout request',
  r_value: '1000',
  period_start: '2026-03-01T12:00',
  period_end: '2026-03-01T13:00',
  energy_value: '0.5',
  energy_unit: 'kWh',
  energy_source: 'Synthetic example fixture',
  energy_class: 'synthetic',
  energy_note: 'Replace with metered or allocated energy and label its class truthfully.',
  carbon_intensity_value: '200',
  carbon_intensity_unit: 'gCO2e/kWh',
  carbon_intensity_source: 'Synthetic grid fixture',
  carbon_intensity_class: 'synthetic',
  carbon_intensity_note: 'Use a location- and time-specific value from a declared source.',
  embodied_value: '150',
  embodied_unit: 'gCO2e',
  embodied_source: 'Synthetic embodied fixture',
  embodied_class: 'synthetic',
  embodied_note: 'Hardware embodied emissions × time share × resource share.',
  assumptions: 'All numeric inputs are illustrative synthetic fixtures, not measurements.\nPUE is not applied; the boundary excludes supporting infrastructure.',
  notes: 'Complete example: O = 0.5 × 200 = 100 g; C = 100 + 150 = 250 g; SCI = 250 / 1000 = 0.25 gCO2e per checkout request.',
};

const PRESET_INCOMPLETE: FormState = {
  ...PRESET_COMPLETE,
  embodied_value: '',
  embodied_source: '',
  embodied_note: '',
  notes: 'Embodied emissions (M) are deliberately left empty — the result must be refused, not guessed.',
};

const INPUT_META: Array<{ key: InputKey; symbol: string; title: string; help: string; units: string[] }> = [
  {
    key: 'energy',
    symbol: 'E',
    title: 'Energy',
    help: 'Energy consumed by the declared boundary over the period. If the boundary includes supporting infrastructure, fold PUE into the kWh figure and say so in the assumptions.',
    units: ENERGY_UNITS,
  },
  {
    key: 'carbon_intensity',
    symbol: 'I',
    title: 'Carbon intensity',
    help: 'Carbon intensity of the energy for the location and time, from a declared source. TraceCarbon does not fetch grid data.',
    units: INTENSITY_UNITS,
  },
  {
    key: 'embodied',
    symbol: 'M',
    title: 'Embodied emissions',
    help: 'Embodied emissions attributable to the boundary for the period: hardware embodied emissions × time share × resource share.',
    units: EMBODIED_UNITS,
  },
];

function parseInput(value: string, unit: string, source: string, evidenceClass: EvidenceClass, note: string): SCIInputValue | null {
  if (value.trim() === '') return null;
  return {
    value: Number(value),
    unit,
    source: source.trim(),
    evidence_class: evidenceClass,
    note: note.trim() === '' ? null : note.trim(),
  };
}

function ReportView({ report }: { report: SCIReport }) {
  const inputs = report.inputs;
  const exportBase = `/api/v1/sci/reports/${encodeURIComponent(report.report_id)}/export`;
  const rows: Array<{ key: InputKey; label: string; symbol: string; normKey: string; normUnit: string }> = [
    { key: 'energy', label: 'Energy', symbol: 'E', normKey: 'energy_kwh', normUnit: 'kWh' },
    { key: 'carbon_intensity', label: 'Carbon intensity', symbol: 'I', normKey: 'carbon_intensity_g_per_kwh', normUnit: 'gCO2e/kWh' },
    { key: 'embodied', label: 'Embodied emissions', symbol: 'M', normKey: 'embodied_g', normUnit: 'gCO2e' },
  ];
  const isComplete = report.status === 'complete' && report.result !== null;

  return (
    <div className="stack">
      <div className={`result-card${isComplete ? '' : ' is-incomplete'}`}>
        <div className="row-between" style={{ alignItems: 'flex-start' }}>
          <div>
            <div className="result-label">
              {isComplete ? 'Software Carbon Intensity · derived result' : 'No SCI result produced'}
            </div>
            {isComplete && report.result ? (
              <>
                <div className="result-value">{fmtSignificant(report.result.sci_value, 6)}</div>
                <div className="result-unit">{report.result.unit}</div>
              </>
            ) : (
              <>
                <div className="result-value">Incomplete</div>
                <div className="result-unit">
                  Missing input{report.missing_inputs.length === 1 ? '' : 's'}:{' '}
                  <strong style={{ color: 'var(--fg)' }}>{report.missing_inputs.join(', ') || 'required input'}</strong>. No
                  partial or default value is produced.
                </div>
              </>
            )}
          </div>
          <div className="row" style={{ gap: 6 }}>
            <Badge tone={isComplete ? 'ok' : 'warn'}>{report.status}</Badge>
            <Badge tone="muted">derived calculation</Badge>
          </div>
        </div>

        <div className="result-formula">
          <div>
            O = E × I ={' '}
            {report.operational_emissions_g != null ? (
              <b>{fmtSignificant(report.operational_emissions_g, 6)} gCO2e</b>
            ) : (
              <span className="faint">not computable</span>
            )}
          </div>
          <div>
            C = O + M ={' '}
            {report.total_emissions_g != null ? (
              <b>{fmtSignificant(report.total_emissions_g, 6)} gCO2e</b>
            ) : (
              <span className="faint">not computable</span>
            )}
          </div>
          <div>
            SCI = C / R ={' '}
            {report.result ? (
              <b>
                {fmtSignificant(report.result.sci_value, 6)} {report.result.unit}
              </b>
            ) : (
              <span className="faint">refused until inputs are complete</span>
            )}
          </div>
        </div>

        <div className="row" style={{ marginTop: 16 }}>
          <a className="btn is-small" href={`${exportBase}?format=markdown`} download={`${report.report_id}.md`}>
            <Icon name="download" size={14} /> Export Markdown
          </a>
          <a className="btn is-small" href={`${exportBase}?format=json`} download={`${report.report_id}.json`}>
            <Icon name="download" size={14} /> Export JSON
          </a>
        </div>
      </div>

      <Notice tone="info" tag="Disclaimer">
        {report.disclaimer}
      </Notice>

      {report.warnings.length > 0 && (
        <div>
          <h3 className="subhead">Warnings ({report.warnings.length})</h3>
          <ul className={`bullet-list ${inputs.energy?.evidence_class === 'synthetic' || inputs.carbon_intensity?.evidence_class === 'synthetic' || inputs.embodied?.evidence_class === 'synthetic' ? 'is-synthetic' : 'is-warn'}`}>
            {report.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <h3 className="subhead">Calculation steps</h3>
        {report.steps.length === 0 ? (
          <p className="field-hint">No steps could be computed from the supplied inputs.</p>
        ) : (
          <div className="table-wrap" tabIndex={0} role="group" aria-label="Calculation steps" style={{ border: '1px solid var(--line)', borderRadius: 'var(--radius)' }}>
            <table className="table steps-table">
              <thead>
                <tr>
                  <th scope="col">Step</th>
                  <th scope="col">Formula</th>
                  <th scope="col" className="is-right">Value</th>
                  <th scope="col">Unit</th>
                </tr>
              </thead>
              <tbody>
                {report.steps.map((step) => (
                  <tr key={step.step}>
                    <td>
                      <span className="cell-strong">{step.description}</span>
                      <span className="cell-sub">{step.step}</span>
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>{step.formula}</td>
                    <td className="is-right num">{fmtSignificant(step.value, 7)}</td>
                    <td className="mono" style={{ fontSize: 12 }}>{step.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div>
        <h3 className="subhead">Inputs, normalisation and provenance</h3>
        <div className="table-wrap" tabIndex={0} role="group" aria-label="Inputs, normalisation and provenance" style={{ border: '1px solid var(--line)', borderRadius: 'var(--radius)' }}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Input</th>
                <th scope="col" className="is-right">Reported → normalised</th>
                <th scope="col">Evidence</th>
                <th scope="col">Source</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ key, label, symbol, normKey, normUnit }) => {
                const input = inputs[key];
                const norm = report.normalized[normKey];
                return (
                  <tr key={key}>
                    <td>
                      <span className="cell-strong">
                        {label} ({symbol})
                      </span>
                      <span className="cell-sub">{input ? `reported in ${input.unit}` : 'required input not supplied'}</span>
                    </td>
                    <td className="is-right num is-nowrap">
                      {input ? (
                        <>
                          {fmtSignificant(input.value, 6)} <span className="faint">{input.unit}</span>
                          <span className="cell-sub">
                            → {norm != null ? `${fmtSignificant(norm, 6)} ${normUnit}` : '—'}
                          </span>
                        </>
                      ) : (
                        <span style={{ color: 'var(--warn)' }}>not supplied</span>
                      )}
                    </td>
                    <td>{input ? <EvidenceBadge value={input.evidence_class} /> : <span className="faint">missing</span>}</td>
                    <td style={{ fontSize: 13 }}>
                      {input?.source ?? <span className="faint">—</span>}
                      {input?.note && <span className="cell-sub" style={{ fontFamily: 'var(--font-sans)', whiteSpace: 'normal' }}>{input.note}</span>}
                    </td>
                  </tr>
                );
              })}
              <tr>
                <td>
                  <span className="cell-strong">Functional unit count (R)</span>
                  <span className="cell-sub">{inputs.functional_unit} — declared by the reporter</span>
                </td>
                <td className="is-right num is-nowrap">
                  {fmtNumber(inputs.r_value, 4)}
                  <span className="cell-sub">→ {fmtNumber(inputs.r_value, 4)} count</span>
                </td>
                <td><span className="faint">declared</span></td>
                <td style={{ fontSize: 13 }}>
                  Counted over the period as declared; TraceCarbon does not verify the count.
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <h3 className="subhead">Declared inputs and boundary</h3>
        <DefinitionList
          items={[
            ['Boundary', inputs.boundary],
            ['Functional unit', inputs.functional_unit],
            ['Period', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(inputs.period_start, true)} → {formatDateTime(inputs.period_end, true)}</span>],
            ['Specification', `${report.specification} (${report.specification_version})`],
            ['Reference standard', report.iso_reference],
            ['Engine', <span className="mono">{report.engine_version}</span>],
            ['Created', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(report.created_at, true)}</span>],
            ...(inputs.notes ? ([['Notes', inputs.notes]] as Array<[string, string]>) : []),
          ]}
        />
      </div>

      {(report.assumptions.length > 0 || report.limitations.length > 0) && (
        <div className="grid grid-2">
          <div>
            <h3 className="subhead">Assumptions</h3>
            {report.assumptions.length === 0 ? (
              <p className="field-hint">No assumptions were recorded. State any here before relying on the result.</p>
            ) : (
              <ul className="bullet-list">
                {report.assumptions.map((item, index) => (
                  <li key={index}>{item}</li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="subhead">Limitations</h3>
            <ul className="bullet-list">
              {report.limitations.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <div>
        <h3 className="subhead">Report fingerprint</h3>
        <div className="hash-line">
          <span>SHA-256</span>
          <code>{report.report_sha256}</code>
          <CopyButton value={report.report_sha256} label="Copy report SHA-256" />
        </div>
        <p className="field-hint" style={{ marginTop: 6 }}>
          Hash of the canonical calculation payload (specification, status, inputs, normalised values, missing inputs,
          warnings, steps and results). Identical inputs yield the same hash; report id and creation time are excluded.
        </p>
      </div>
    </div>
  );
}

export function SciPage() {
  const history = useApi<SCIReportsResponse>('/api/v1/sci/reports?limit=30');
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [posted, setPosted] = useState<SCIReport | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const selected = useMemo(() => {
    const reports = history.data?.reports ?? [];
    if (selectedId) return reports.find((report) => report.report_id === selectedId) ?? posted;
    return posted ?? reports[0] ?? null;
  }, [history.data, posted, selectedId]);

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  function loadPreset(preset: FormState) {
    setForm(preset);
    setFormError(null);
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    const rValue = Number(form.r_value);
    if (!Number.isFinite(rValue) || rValue <= 0) {
      setFormError('Functional unit count (R) must be a number greater than 0.');
      return;
    }
    const start = fromUtcInput(form.period_start);
    const end = fromUtcInput(form.period_end);
    if (!start || !end) {
      setFormError('Enter both the period start and period end (UTC).');
      return;
    }
    if (new Date(end).getTime() <= new Date(start).getTime()) {
      setFormError('The period end must be later than the period start.');
      return;
    }
    const numericErrors: string[] = [];
    for (const meta of INPUT_META) {
      const raw = form[`${meta.key}_value` as const].trim();
      if (raw === '') continue;
      const parsed = Number(raw);
      if (!Number.isFinite(parsed) || parsed < 0) {
        numericErrors.push(`${meta.title} (${meta.symbol}) must be a number of 0 or more.`);
      }
      if (form[`${meta.key}_source` as const].trim() === '') {
        numericErrors.push(`${meta.title} (${meta.symbol}) has a value but no declared source.`);
      }
    }
    if (numericErrors.length > 0) {
      setFormError(numericErrors.join(' '));
      return;
    }

    const request: SCICalculationRequest = {
      boundary: form.boundary.trim(),
      functional_unit: form.functional_unit.trim(),
      r_value: rValue,
      period_start: start,
      period_end: end,
      energy: parseInput(form.energy_value, form.energy_unit, form.energy_source, form.energy_class, form.energy_note),
      carbon_intensity: parseInput(
        form.carbon_intensity_value,
        form.carbon_intensity_unit,
        form.carbon_intensity_source,
        form.carbon_intensity_class,
        form.carbon_intensity_note,
      ),
      embodied: parseInput(form.embodied_value, form.embodied_unit, form.embodied_source, form.embodied_class, form.embodied_note),
      assumptions: form.assumptions
        .split('\n')
        .map((line) => line.trim())
        .filter(Boolean),
      notes: form.notes.trim() === '' ? null : form.notes.trim(),
    };

    setSubmitting(true);
    try {
      const report = await apiSend<SCIReport>('/api/v1/sci/calculate', { json: request });
      setPosted(report);
      setSelectedId(null);
      history.reload();
    } catch (error) {
      setFormError(errorMessage(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <PageHead
        eyebrow="Ledger 05 · SCI workspace"
        title="Calculate, with every input on the record."
        lede="Software Carbon Intensity is a rate: gCO2e per functional unit. State the boundary, quantify E, I, M and R, and report the method. TraceCarbon refuses a result when an input is missing and keeps the calculation separate from observations and allocations."
        side={
          <a className="btn" href="https://sci.greensoftware.foundation/" target="_blank" rel="noreferrer">
            SCI specification v1.1.0 <Icon name="external" size={14} />
          </a>
        }
      />

      <div className="sci-layout">
        <Panel
          title="New calculation"
          eyebrow="Declaration form"
          description="All numeric inputs are declared by you with an evidence class. Nothing is auto-filled from the ledger and nothing is sent anywhere except your local TraceCarbon API."
          accent
        >
          <form onSubmit={onSubmit} noValidate>
            <div className="form-section">
              <div className="form-section-title">
                Declaration <small>boundary and functional unit</small>
              </div>
              <div className="form-grid">
                <div className="field span-2">
                  <label className="field-label" htmlFor="sci-boundary">
                    System boundary <span className="opt">required</span>
                  </label>
                  <textarea
                    id="sci-boundary"
                    className={`textarea${formError && !form.boundary.trim() ? ' has-error' : ''}`}
                    rows={2}
                    maxLength={2000}
                    placeholder="Which software, hardware and supporting infrastructure are in scope?"
                    value={form.boundary}
                    onChange={(event) => update('boundary', event.target.value)}
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="sci-fu">
                    Functional unit <span className="opt">required</span>
                  </label>
                  <input
                    id="sci-fu"
                    className="input"
                    type="text"
                    maxLength={160}
                    placeholder="e.g. API request"
                    value={form.functional_unit}
                    onChange={(event) => update('functional_unit', event.target.value)}
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="sci-r">
                    R value <span className="opt">count &gt; 0</span>
                  </label>
                  <input
                    id="sci-r"
                    className="input is-mono"
                    type="number"
                    inputMode="decimal"
                    min="0"
                    step="any"
                    placeholder="e.g. 1000"
                    value={form.r_value}
                    onChange={(event) => update('r_value', event.target.value)}
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="sci-start">
                    Period start (UTC)
                  </label>
                  <input
                    id="sci-start"
                    className="input is-mono"
                    type="datetime-local"
                    value={form.period_start}
                    onChange={(event) => update('period_start', event.target.value)}
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="sci-end">
                    Period end (UTC)
                  </label>
                  <input
                    id="sci-end"
                    className="input is-mono"
                    type="datetime-local"
                    value={form.period_end}
                    onChange={(event) => update('period_end', event.target.value)}
                  />
                </div>
              </div>
              <p className="field-hint" style={{ marginTop: 8 }}>
                Date and time fields are interpreted and displayed as UTC, matching the API.
              </p>
            </div>

            {INPUT_META.map((meta) => {
              const value = form[`${meta.key}_value` as const];
              const unit = form[`${meta.key}_unit` as const];
              const source = form[`${meta.key}_source` as const];
              const cls = form[`${meta.key}_class` as const];
              const note = form[`${meta.key}_note` as const];
              const ids = {
                value: `sci-${meta.key}-value`,
                unit: `sci-${meta.key}-unit`,
                source: `sci-${meta.key}-source`,
                cls: `sci-${meta.key}-class`,
                note: `sci-${meta.key}-note`,
              };
              return (
                <div className="form-section" key={meta.key}>
                  <div className="form-section-title">
                    <span className="symbol">{meta.symbol}</span>
                    {meta.title} <small>{meta.help}</small>
                  </div>
                  <div className="form-grid">
                    <div className="field">
                      <label className="field-label" htmlFor={ids.value}>
                        Value <span className="opt">blank = missing</span>
                      </label>
                      <div className="input-group">
                        <input
                          id={ids.value}
                          className="input is-mono"
                          type="number"
                          inputMode="decimal"
                          min="0"
                          step="any"
                          placeholder="Not supplied"
                          aria-describedby={`${ids.value}-hint`}
                          value={value}
                          onChange={(event) => update(`${meta.key}_value` as const, event.target.value)}
                        />
                        <select
                          id={ids.unit}
                          className="select"
                          aria-label={`${meta.title} unit`}
                          value={unit}
                          onChange={(event) => update(`${meta.key}_unit` as const, event.target.value)}
                        >
                          {meta.units.map((option) => (
                            <option key={option} value={option}>
                              {option}
                            </option>
                          ))}
                        </select>
                      </div>
                      <span id={`${ids.value}-hint`} className="field-hint">
                        {value.trim() === ''
                              ? `No ${meta.title} value — the report will be marked incomplete if this input is required.`
                              : `Unit: ${unit}. Normalised automatically.`}
                      </span>
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor={ids.cls}>
                        Evidence class
                      </label>
                      <select
                        id={ids.cls}
                        className="select"
                        aria-describedby={`${ids.cls}-hint`}
                        value={cls}
                        onChange={(event) => update(`${meta.key}_class` as const, event.target.value as EvidenceClass)}
                      >
                        {CLASSES.map((option) => (
                          <option key={option} value={option}>
                            {option}
                          </option>
                        ))}
                      </select>
                      <span id={`${ids.cls}-hint`} className="field-hint">
                        {CLASS_HINTS[cls]}
                      </span>
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor={ids.source}>
                        Source <span className="opt">required with a value</span>
                      </label>
                      <input
                        id={ids.source}
                        className="input"
                        type="text"
                        maxLength={300}
                        placeholder={meta.key === 'carbon_intensity' ? 'Grid operator, region and interval' : 'Meter, export or calculation'}
                        value={source}
                        onChange={(event) => update(`${meta.key}_source` as const, event.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label className="field-label" htmlFor={ids.note}>
                        Note <span className="opt">optional</span>
                      </label>
                      <input
                        id={ids.note}
                        className="input"
                        type="text"
                        maxLength={300}
                        placeholder="Method, allocation or caveat"
                        value={note}
                        onChange={(event) => update(`${meta.key}_note` as const, event.target.value)}
                      />
                    </div>
                  </div>
                </div>
              );
            })}

            <div className="form-section">
              <div className="form-section-title">
                Assumptions and notes <small>one assumption per line</small>
              </div>
              <div className="form-grid">
                <div className="field span-2">
                  <label className="field-label" htmlFor="sci-assumptions">
                    Assumptions <span className="opt">optional</span>
                  </label>
                  <textarea
                    id="sci-assumptions"
                    className="textarea"
                    rows={3}
                    placeholder={'e.g. PUE of 1.2 already folded into E\nEmbodied emissions use a 4-year server lifetime'}
                    value={form.assumptions}
                    onChange={(event) => update('assumptions', event.target.value)}
                  />
                </div>
                <div className="field span-2">
                  <label className="field-label" htmlFor="sci-notes">
                    Notes <span className="opt">optional</span>
                  </label>
                  <input
                    id="sci-notes"
                    className="input"
                    type="text"
                    maxLength={600}
                    value={form.notes}
                    onChange={(event) => update('notes', event.target.value)}
                  />
                </div>
              </div>
            </div>

            {formError && (
              <div style={{ marginBottom: 14 }}>
                <Notice tone="danger" tag="Check the form">
                  {formError}
                </Notice>
              </div>
            )}

            <div className="row-between" style={{ gap: 10 }}>
              <button type="submit" className="btn is-primary" disabled={submitting}>
                {submitting ? 'Calculating…' : 'Calculate and record SCI'}
              </button>
              <div className="row" style={{ gap: 6 }}>
                <button type="button" className="btn is-small is-ghost" onClick={() => loadPreset(PRESET_COMPLETE)}>
                  Load synthetic complete example
                </button>
                <button type="button" className="btn is-small is-ghost" onClick={() => loadPreset(PRESET_INCOMPLETE)}>
                  Load missing-M example
                </button>
                <button type="button" className="btn is-small is-ghost" onClick={() => loadPreset(EMPTY_FORM)}>
                  Clear
                </button>
              </div>
            </div>
          </form>
        </Panel>

        <div className="stack">
          {selected ? (
            <Panel
              title="Report"
              eyebrow={`${selected.status === 'complete' ? 'Complete' : 'Incomplete'} · ${selected.report_id}`}
              description="Derived calculation, stored with its inputs, steps, warnings and fingerprint."
              actions={
                <>
                  <Badge tone={selected.status === 'complete' ? 'ok' : 'warn'}>{selected.status}</Badge>
                  <CopyButton value={selected.report_id} label="Copy report id" />
                </>
              }
            >
              <ReportView report={selected} />
            </Panel>
          ) : (
            <Panel title="Report" eyebrow="Nothing selected">
              <EmptyState title="No SCI report yet">
                Fill in the declaration on the left — or load one of the synthetic examples — and calculate. The stored
                report, its arithmetic steps and export buttons will appear here.
              </EmptyState>
            </Panel>
          )}

          <Panel
            title="Report history"
            eyebrow={history.data ? `${history.data.total} stored · newest first` : 'Loading'}
            description="Every calculation is kept. Recalculate when inputs change; the old report is not overwritten."
            flush
          >
            {history.loading && !history.data && <Loading label="Loading SCI reports" />}
            {history.error && (
              <div style={{ padding: 16 }}>
                <ErrorNotice message={history.error} requestId={history.errorRequestId} onRetry={history.reload} />
              </div>
            )}
            {history.data && history.data.reports.length === 0 && (
              <EmptyState title="No reports stored yet" />
            )}
            {history.data && history.data.reports.length > 0 && (
              <div className="history-list">
                {history.data.reports.map((report) => {
                  const active = selected?.report_id === report.report_id;
                  return (
                    <button
                      key={report.report_id}
                      type="button"
                      className="history-item"
                      aria-current={active ? 'true' : undefined}
                      onClick={() => {
                        setSelectedId(report.report_id);
                        setPosted(null);
                      }}
                    >
                      <span className="history-top">
                        <span className="history-name">
                          {report.result
                            ? `${fmtSignificant(report.result.sci_value, 5)} ${report.result.unit}`
                            : 'No result — incomplete'}
                        </span>
                        <Badge tone={report.status === 'complete' ? 'ok' : 'warn'}>{report.status}</Badge>
                      </span>
                      <span className="history-sub">
                        {shortId(report.report_id, 14, 0)} · {formatDateTime(report.created_at)} · {report.inputs.functional_unit}
                      </span>
                      <span className="history-sub" style={{ fontFamily: 'var(--font-sans)' }}>
                        {report.inputs.boundary}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>

          <Notice tone="warn" tag="Boundary note">
            A stored ledger observation is not automatically an SCI input. If you enter an allocated share as E,
            label it <strong>allocated</strong>; if you enter a modelled CodeCarbon figure, label it{' '}
            <strong>estimated</strong>. TraceCarbon does not supply carbon intensity or embodied-emissions factors and
            does not certify compliance with ISO/IEC 21031:2024.
          </Notice>
        </div>
      </div>
    </>
  );
}
