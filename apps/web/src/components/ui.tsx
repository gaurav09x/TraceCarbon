import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { classNames } from '../format';

/* ------------------------------------------------------------------ icons */

type IconName = 'menu' | 'copy' | 'check' | 'external' | 'retry' | 'arrow' | 'close' | 'download' | 'lock';

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const common = {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.8,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
    focusable: false as const,
  };
  switch (name) {
    case 'menu':
      return (
        <svg {...common}>
          <path d="M4 7h16M4 12h16M4 17h16" />
        </svg>
      );
    case 'copy':
      return (
        <svg {...common}>
          <rect x="9" y="9" width="11" height="11" rx="1.5" />
          <path d="M5 15H4.5A1.5 1.5 0 0 1 3 13.5v-9A1.5 1.5 0 0 1 4.5 3h9A1.5 1.5 0 0 1 15 4.5V5" />
        </svg>
      );
    case 'check':
      return (
        <svg {...common}>
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      );
    case 'external':
      return (
        <svg {...common}>
          <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
        </svg>
      );
    case 'retry':
      return (
        <svg {...common}>
          <path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />
        </svg>
      );
    case 'arrow':
      return (
        <svg {...common}>
          <path d="M5 12h14M13 6l6 6-6 6" />
        </svg>
      );
    case 'close':
      return (
        <svg {...common}>
          <path d="M6 6l12 12M18 6 6 18" />
        </svg>
      );
    case 'download':
      return (
        <svg {...common}>
          <path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 20h14" />
        </svg>
      );
    case 'lock':
      return (
        <svg {...common}>
          <rect x="5" y="11" width="14" height="9" rx="1.5" />
          <path d="M8 11V8a4 4 0 0 1 8 0v3" />
        </svg>
      );
  }
}

/* ------------------------------------------------------------------ brand mark */

export function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" focusable="false">
        <path d="M19 7.5A8.5 8.5 0 1 0 19 16.5" stroke="#22C55E" strokeWidth="2.2" strokeLinecap="round" />
        <path d="M11 12h10" stroke="#F8FAFC" strokeWidth="1.4" strokeLinecap="round" opacity="0.85" />
        <circle cx="11" cy="12" r="2" fill="#0b1220" stroke="#F8FAFC" strokeWidth="1.4" />
      </svg>
    </span>
  );
}

/* ------------------------------------------------------------------ badges */

const EVIDENCE_LABELS: Record<string, string> = {
  measured: 'Measured',
  estimated: 'Estimated',
  allocated: 'Allocated',
  synthetic: 'Synthetic',
};

const EVIDENCE_TITLES: Record<string, string> = {
  measured: 'Measured: reported by a hardware counter or platform telemetry with direct_measurement = true.',
  estimated: 'Estimated: modelled or derived by a tool, not a direct measurement of this target.',
  allocated: 'Allocated: a share of an observation assigned by policy, not a measurement of this span.',
  synthetic: 'Synthetic: generated for demonstration; not a measurement of any real system.',
};

export function EvidenceBadge({ value, title }: { value: string; title?: string }) {
  return (
    <span className={`evidence is-${value}`} title={title ?? EVIDENCE_TITLES[value]}>
      {EVIDENCE_LABELS[value] ?? value}
    </span>
  );
}

export function Badge({
  children,
  tone = 'default',
  title,
}: {
  children: ReactNode;
  tone?: 'default' | 'ok' | 'err' | 'warn' | 'info' | 'muted' | 'solid';
  title?: string;
}) {
  const cls = tone === 'default' ? 'badge' : `badge is-${tone}`;
  return (
    <span className={cls} title={title}>
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ layout blocks */

export function Panel({
  title,
  eyebrow,
  description,
  actions,
  children,
  footer,
  flush = false,
  accent = false,
  className,
  id,
}: {
  title?: ReactNode;
  eyebrow?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  flush?: boolean;
  accent?: boolean;
  className?: string;
  id?: string;
}) {
  const headingId = useId();
  return (
    <section id={id} className={classNames('panel', accent && 'panel-accent', className)} aria-labelledby={title ? headingId : undefined}>
      {(title || actions) && (
        <header className="panel-head">
          <div>
            {eyebrow && <span className="panel-eyebrow">{eyebrow}</span>}
            {title && (
              <h2 id={headingId} className="panel-title">
                {title}
              </h2>
            )}
            {description && <p className="panel-desc">{description}</p>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </header>
      )}
      <div className={classNames('panel-body', flush && 'is-flush')}>{children}</div>
      {footer && <footer className="panel-foot">{footer}</footer>}
    </section>
  );
}

export function Notice({
  tone = 'info',
  tag,
  children,
}: {
  tone?: 'info' | 'warn' | 'danger' | 'ok' | 'synthetic';
  tag?: string;
  children: ReactNode;
}) {
  const isSynthetic = tone === 'synthetic';
  return (
    <div className={classNames('notice', isSynthetic ? 'is-synthetic' : `is-${tone}`)} role={tone === 'danger' ? 'alert' : undefined}>
      {tag && <span className="notice-tag">{tag}</span>}
      <div>{children}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ async states */

export function Loading({ label = 'Loading ledger data' }: { label?: string }) {
  return (
    <div className="skeleton" role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">{label}…</span>
      <span />
      <span />
      <span />
    </div>
  );
}

export function ErrorNotice({ message, requestId, onRetry }: { message: string; requestId?: string | null; onRetry?: () => void }) {
  return (
    <div className="notice is-danger" role="alert">
      <span className="notice-tag">Error</span>
      <div className="row-between" style={{ flex: 1 }}>
        <div style={{ minWidth: 0 }}>
          <span>{message}</span>
          {requestId && (
            <div className="field-hint" style={{ overflowWrap: 'anywhere' }}>
              Request ID: <span className="mono">{requestId}</span>
            </div>
          )}
        </div>
        {onRetry && (
          <button type="button" className="btn is-small" onClick={onRetry}>
            <Icon name="retry" size={14} /> Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state-block">
      <strong>{title}</strong>
      {children && <div>{children}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ copy */

export function CopyButton({ value, label = 'Copy' }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  async function copy() {
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(value);
        ok = true;
      }
    } catch {
      ok = false;
    }
    if (!ok) {
      try {
        const area = document.createElement('textarea');
        area.value = value;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        ok = document.execCommand('copy');
        document.body.removeChild(area);
      } catch {
        ok = false;
      }
    }
    if (ok) {
      setCopied(true);
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1800);
    }
  }

  return (
    <>
      <button type="button" className="icon-btn" onClick={() => void copy()} aria-label={label} title={label}>
        <Icon name={copied ? 'check' : 'copy'} size={15} />
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {copied ? 'Copied to clipboard' : ''}
      </span>
    </>
  );
}

export function CodeBlock({ code, wrap = false, copyLabel }: { code: string; wrap?: boolean; copyLabel?: string }) {
  return (
    <div className="copy-row">
      <pre className={classNames('code-block', wrap && 'is-wrap')} tabIndex={0}>
        <code>{code}</code>
      </pre>
      <CopyButton value={code} label={copyLabel ?? 'Copy code'} />
    </div>
  );
}

/* ------------------------------------------------------------------ pagination */

export function Pagination({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) {
    return (
      <div className="pagination">
        <span>
          {total} {total === 1 ? 'record' : 'records'}
        </span>
      </div>
    );
  }
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.ceil(total / limit);
  const from = offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav className="pagination" aria-label="Pagination">
      <span>
        Records <span className="num">{from}</span>–<span className="num">{to}</span> of <span className="num">{total}</span>
        <span className="faint"> · page {page} / {pages}</span>
      </span>
      <div className="pagination-controls">
        <button type="button" className="btn is-small" disabled={offset <= 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          Previous
        </button>
        <button
          type="button"
          className="btn is-small"
          disabled={offset + limit >= total}
          onClick={() => onChange(offset + limit)}
        >
          Next
        </button>
      </div>
    </nav>
  );
}

/* ------------------------------------------------------------------ bars */

export function BarRow({
  label,
  value,
  max,
  display,
  tone = '',
}: {
  label: ReactNode;
  value: number;
  max: number;
  display: string;
  tone?: string;
}) {
  const width = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div className="bar-row">
      <div>{label}</div>
      <div className="bar-track" role="presentation">
        <div className={classNames('bar-fill', tone && `is-${tone}`)} style={{ width: `${width}%` }} />
      </div>
      <div className="bar-value">{display}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ fields */

export function Field({
  label,
  htmlFor,
  hint,
  optional,
  children,
  className,
}: {
  label: ReactNode;
  htmlFor: string;
  hint?: ReactNode;
  optional?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={classNames('field', className)}>
      <label className="field-label" htmlFor={htmlFor}>
        <span>{label}</span>
        {optional && <span className="opt">optional</span>}
      </label>
      {children}
      {hint && (
        <span className="field-hint" id={`${htmlFor}-hint`}>
          {hint}
        </span>
      )}
    </div>
  );
}

export function DefinitionList({ items }: { items: Array<[ReactNode, ReactNode]> }) {
  return (
    <dl className="def-list">
      {items.map(([term, detail], index) => (
        <div key={index} style={{ display: 'contents' }}>
          <dt>{term}</dt>
          <dd>{detail}</dd>
        </div>
      ))}
    </dl>
  );
}
