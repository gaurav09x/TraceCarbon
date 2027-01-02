import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ErrorNotice, EvidenceBadge, Pagination } from '../components/ui';
import {
  classNames,
  formatDuration,
  formatJoules,
  formatKwh,
  formatWh,
  fmtSignificant,
  fromUtcInput,
  percent,
  prettyLabel,
  prettyMethod,
  shortId,
  targetLabel,
  toLocalInput,
} from '../format';

describe('format helpers', () => {
  it('formats joules, tiny scientific values and percentages', () => {
    expect(formatJoules(1234.56)).toBe('1,234.6 J');
    expect(formatJoules(null)).toBe('—');
    expect(fmtSignificant(0.00025, 4)).toBe('0.00025');
    expect(percent(0.8125)).toBe('81.3%');
    expect(percent(null)).toBe('—');
  });

  it('formats durations across unit boundaries', () => {
    expect(formatDuration(0.25)).toBe('250 µs');
    expect(formatDuration(250)).toBe('250 ms');
    expect(formatDuration(2500)).toBe('2.5 s');
    expect(formatDuration(125_000)).toBe('2.08 min');
    expect(formatDuration(null)).toBe('—');
  });

  it('formats kWh and Wh across boundaries', () => {
    expect(formatKwh(3_600_000)).toBe('1 kWh');
    expect(formatKwh(3600)).toBe('0.001 kWh');
    expect(formatKwh(0)).toBe('0 kWh');
    expect(formatKwh(null)).toBe('—');
    expect(formatKwh(undefined)).toBe('—');
    expect(formatWh(3600)).toBe('1 Wh');
    expect(formatWh(7200)).toBe('2 Wh');
    expect(formatWh(3599)).toBe('3,599 J');
    expect(formatWh(0)).toBe('0 J');
    expect(formatWh(null)).toBe('—');
  });

  it('shortens ids and prettifies labels and methods', () => {
    expect(shortId(null)).toBe('—');
    expect(shortId('')).toBe('—');
    expect(shortId('abc')).toBe('abc');
    expect(shortId('123456789012345')).toBe('123456789012345');
    expect(shortId('1234567890123456')).toBe('1234567890…3456');
    expect(shortId('1234567890123456', 10, 0)).toBe('1234567890…');
    expect(shortId('1234567890123456', 10, -1)).toBe('1234567890…');
    expect(prettyLabel('a_b_c')).toBe('a b c');
    expect(prettyLabel('')).toBe('');
    expect(prettyMethod('measured_platform_telemetry')).toBe('Measured · platform telemetry');
    expect(prettyMethod('measured_hardware_counter')).toBe('Measured · hardware counter');
    expect(prettyMethod('modeled_estimate')).toBe('Modelled estimate');
    expect(prettyMethod('synthetic_fixture')).toBe('Synthetic fixture');
    expect(prettyMethod('custom_method')).toBe('custom method');
    expect(prettyMethod('')).toBe('');
  });

  it('converts datetime inputs and joins class names', () => {
    expect(toLocalInput(null)).toBe('');
    expect(toLocalInput('')).toBe('');
    expect(toLocalInput('not-a-date')).toBe('');
    expect(toLocalInput('2027-01-01T12:00:00Z')).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    expect(fromUtcInput('')).toBe('');
    expect(fromUtcInput('2027-01-01T12:00')).toBe('2027-01-01T12:00:00.000Z');
    expect(fromUtcInput('2027-01-01T12:00:30')).toBe('2027-01-01T12:00:30.000Z');
    expect(fromUtcInput('not-a-date')).toBe('');
    expect(classNames('a', false, null, undefined, 'b')).toBe('a b');
    expect(classNames()).toBe('');
    expect(classNames('')).toBe('');
  });

  it('describes targets by strongest identity', () => {
    expect(targetLabel({ container_name: 'storefront', container_id: 'ctr-1234567890', host_name: 'demo-host' })).toBe(
      'container storefront · ctr-12345678…',
    );
    expect(targetLabel({ host_name: 'demo-host', service_name: 'storefront' })).toBe('host demo-host');
    expect(targetLabel({ service_name: 'billing' })).toBe('service billing');
    expect(targetLabel({})).toBe('unidentified target');
  });
});

describe('EvidenceBadge', () => {
  it('renders the visible evidence class and an explanatory title', () => {
    render(<EvidenceBadge value="allocated" />);
    const badge = screen.getByText('Allocated');
    expect(badge).toHaveClass('evidence', 'is-allocated');
    expect(badge).toHaveAttribute('title', expect.stringContaining('not a measurement'));
  });
});

describe('ErrorNotice', () => {
  it('announces the message and full request id without changing retry', async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    const requestId = '123456789012345678901234567890ab';
    const { rerender } = render(<ErrorNotice message="Server error" requestId={requestId} onRetry={retry} />);
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Server error');
    expect(alert).toHaveTextContent(`Request ID: ${requestId}`);
    expect(within(alert).getByText(requestId)).toBeVisible();
    await user.tab();
    expect(within(alert).getByRole('button', { name: 'Retry' })).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(retry).toHaveBeenCalledOnce();

    rerender(<ErrorNotice message="Network error" requestId={null} onRetry={retry} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Network error');
    expect(screen.queryByText(/Request ID:/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeVisible();
  });

  it('omits the request id and retry button when neither is available', () => {
    render(<ErrorNotice message="Unknown error" />);
    expect(screen.getByRole('alert')).toHaveTextContent('Unknown error');
    expect(screen.queryByText(/Request ID:/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
  });
});

describe('Pagination', () => {
  it('reports a single page without navigation buttons', () => {
    render(<Pagination total={12} limit={25} offset={0} onChange={() => undefined} />);
    expect(screen.getByText('12 records')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Next' })).not.toBeInTheDocument();
  });

  it('moves between pages and disables impossible moves', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const { rerender } = render(<Pagination total={120} limit={25} offset={0} onChange={onChange} />);
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Next' }));
    expect(onChange).toHaveBeenCalledWith(25);

    rerender(<Pagination total={120} limit={25} offset={100} onChange={onChange} />);
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Previous' }));
    expect(onChange).toHaveBeenCalledWith(75);
  });
});
