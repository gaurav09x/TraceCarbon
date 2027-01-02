import { useEffect, useMemo, useRef, useState } from 'react';
import { useApi, usePolling } from './hooks/useApi';
import { hrefFor, useHashLocation } from './router';
import type { HealthResponse, Overview } from './types';
import { BrandMark, Icon } from './components/ui';
import { TokenControl } from './components/TokenControl';
import { classNames } from './format';
import { OverviewPage } from './pages/Overview';
import { ServicesPage } from './pages/Services';
import { TracesPage } from './pages/Traces';
import { TraceDetailPage } from './pages/TraceDetail';
import { MeasurementsPage } from './pages/Measurements';
import { SciPage } from './pages/Sci';
import { IntegrationsPage } from './pages/Integrations';

interface NavItem {
  index: string;
  label: string;
  path: string;
  section: string;
  title: string;
  match: (section: string, segments: string[]) => boolean;
}

const NAV: NavItem[] = [
  {
    index: '01',
    label: 'Overview',
    path: '/overview',
    section: 'overview',
    title: 'Overview',
    match: (section) => section === 'overview' || section === '',
  },
  {
    index: '02',
    label: 'Services',
    path: '/services',
    section: 'services',
    title: 'Services',
    match: (section) => section === 'services',
  },
  {
    index: '03',
    label: 'Traces',
    path: '/traces',
    section: 'traces',
    title: 'Traces',
    match: (section) => section === 'traces',
  },
  {
    index: '04',
    label: 'Measurements',
    path: '/measurements',
    section: 'measurements',
    title: 'Measurements',
    match: (section) => section === 'measurements',
  },
  {
    index: '05',
    label: 'SCI workspace',
    path: '/sci',
    section: 'sci',
    title: 'SCI workspace',
    match: (section) => section === 'sci',
  },
  {
    index: '06',
    label: 'Integrations',
    path: '/integrations',
    section: 'integrations',
    title: 'Integrations',
    match: (section) => section === 'integrations',
  },
];

function isServerSynthetic(overview: Overview | null): boolean {
  if (!overview) return false;
  if (overview.synthetic_data_present) return true;
  return Object.prototype.hasOwnProperty.call(overview.observations_by_evidence_class, 'synthetic');
}

export function App() {
  const { location } = useHashLocation();
  // The drawer is tied to the route it was opened on, so navigating (including Back/Forward)
  // closes it without an effect that writes state.
  const [navOpenFor, setNavOpenFor] = useState<string | null>(null);
  const navOpen = navOpenFor === location.raw;
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const restoreFocusRef = useRef(false);
  const closeNav = () => setNavOpenFor(null);
  const dismissNav = () => {
    restoreFocusRef.current = true;
    setNavOpenFor(null);
  };
  const section = location.segments[0] ?? 'overview';
  const param = location.segments[1];
  const current = NAV.find((item) => item.match(section, location.segments)) ?? NAV[0];

  const health = useApi<HealthResponse>('/api/v1/health');
  const overview = useApi<Overview>('/api/v1/overview');
  usePolling(health.reload, 30_000);
  usePolling(overview.reload, 20_000);
  const synthetic = isServerSynthetic(overview.data);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.raw]);

  useEffect(() => {
    if (!navOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        restoreFocusRef.current = true;
        setNavOpenFor(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [navOpen]);

  useEffect(() => {
    if (navOpen) {
      const target =
        sidebarRef.current?.querySelector<HTMLElement>(
          'a[href], button:not(:disabled), [tabindex]:not([tabindex="-1"])',
        ) ?? sidebarRef.current;
      target?.focus();
    } else if (restoreFocusRef.current) {
      restoreFocusRef.current = false;
      menuButtonRef.current?.focus();
    }
  }, [navOpen]);

  useEffect(() => {
    document.title =
      section === 'traces' && param ? 'Trace detail · TraceCarbon' : `${current.title} · TraceCarbon`;
  }, [current.title, section, param]);

  const counts = useMemo(() => overview.data?.totals ?? null, [overview.data]);

  let page;
  if (section === 'services') {
    page = <ServicesPage />;
  } else if (section === 'traces' && param) {
    page = <TraceDetailPage traceId={param} />;
  } else if (section === 'traces') {
    page = <TracesPage />;
  } else if (section === 'measurements') {
    page = <MeasurementsPage />;
  } else if (section === 'sci') {
    page = <SciPage />;
  } else if (section === 'integrations') {
    page = <IntegrationsPage />;
  } else {
    page = <OverviewPage overview={overview.data} loading={overview.loading && !overview.data} error={overview.error} errorRequestId={overview.errorRequestId} onRetry={overview.reload} />;
  }

  const authRequired = health.errorStatus === 401;
  const apiDown = health.error !== null;

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to ledger content
      </a>

      {navOpen && <button type="button" className="scrim" aria-label="Close navigation" onClick={dismissNav} />}

      <aside
        ref={sidebarRef}
        className={classNames('sidebar', navOpen && 'is-open')}
        id="primary-navigation"
        aria-label="Ledger navigation"
      >
        <a className="brand" href="#/overview" onClick={closeNav}>
          <BrandMark />
          <span>
            <span className="brand-name">
              Trace<strong>Carbon</strong>
            </span>
            <span className="brand-sub">Evidence ledger</span>
          </span>
        </a>

        <div className="nav-group-label">Ledger</div>
        <nav aria-label="Sections">
          <ul className="nav-list">
            {NAV.map((item) => {
              const active = item.match(section, location.segments);
              const badge =
                item.section === 'traces' && counts
                  ? counts.traces
                  : item.section === 'services' && counts
                    ? counts.services
                    : item.section === 'measurements' && counts
                      ? counts.observations
                      : null;
              return (
                <li key={item.path}>
                  <a
                    className="nav-link"
                    href={hrefFor(item.path)}
                    aria-current={active ? 'page' : undefined}
                    onClick={closeNav}
                  >
                    <span className="nav-index" aria-hidden="true">
                      {item.index}
                    </span>
                    <span>{item.label}</span>
                    {badge != null && (
                      <span className="nav-count" aria-label={`${badge} stored`}>
                        {badge}
                      </span>
                    )}
                  </a>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="sidebar-rule" />

        <p className="sidebar-note">
          <strong>Nothing here is inferred silently.</strong> Every quantity keeps its source, unit, window, method and
          evidence class — and an allocated share is never labelled a measurement.
        </p>

        <div className="sidebar-foot">
          <div className="sidebar-foot-row">
            <span className="row" style={{ gap: 8 }}>
              <span className={classNames('pulse', apiDown ? 'is-down' : health.data ? '' : 'is-idle')} aria-hidden="true" />
              <span>
                {authRequired
                  ? 'API token required'
                  : apiDown
                    ? 'API unreachable'
                    : health.data
                      ? `API v${health.data.api_version} · schema ${health.data.schema_version}`
                      : 'Connecting…'}
              </span>
            </span>
          </div>
          <TokenControl authRequired={authRequired} />
          <div className="sidebar-foot-row">
            <span>v{health.data?.version ?? '0.3.0'}</span>
            <span className="row" style={{ gap: 12 }}>
              <a href="/docs" target="_blank" rel="noreferrer">
                API docs
              </a>
              <a href="https://sci.greensoftware.foundation/" target="_blank" rel="noreferrer">
                SCI spec
              </a>
            </span>
          </div>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <button
            ref={menuButtonRef}
            type="button"
            className="menu-button"
            aria-label={navOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={navOpen}
            aria-controls="primary-navigation"
            onClick={() => setNavOpenFor(navOpen ? null : location.raw)}
          >
            <Icon name={navOpen ? 'close' : 'menu'} size={20} />
          </button>
          <a className="brand" href="#/overview">
            <BrandMark />
            <span className="brand-name">
              Trace<strong>Carbon</strong>
            </span>
          </a>
        </header>

        {synthetic && (
          <div className="synthetic-strip" role="status">
            <span className="notice-tag">Synthetic</span>
            <span>
              This ledger contains synthetic demo data. Synthetic observations and reports are generated fixtures — they
              are not measurements of any real system.
            </span>
          </div>
        )}

        <main id="main-content" className="page" tabIndex={-1}>
          {page}
        </main>
      </div>
    </div>
  );
}
