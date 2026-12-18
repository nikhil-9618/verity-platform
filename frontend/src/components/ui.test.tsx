import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Alert, Badge, Button, EmptyState, KeyValue, ScoreBar, Spinner, toneFor } from './ui';

describe('forensic UI primitives', () => {
  it('renders classification badges with readable labels and tones', () => {
    render(<Badge value="SUSPICIOUS" />);
    expect(screen.getByText('SUSPICIOUS')).toBeInTheDocument();
    expect(toneFor('GENUINE')).toContain('emerald');
    expect(toneFor('SUSPICIOUS')).toContain('rose');
    expect(toneFor('INCONCLUSIVE')).toContain('amber');
    expect(toneFor('DEVELOPMENT_CALIBRATION_ONLY')).toContain('amber');
    expect(toneFor(null)).toContain('slate');
  });

  it('renders a score bar with an accessible description of thresholds', () => {
    render(<ScoreBar score={0.8123} thresholdLow={0.3} thresholdHigh={0.7} classification="SUSPICIOUS" />);
    const bar = screen.getByRole('img');
    expect(bar).toHaveAttribute(
      'aria-label',
      'Decision score 0.8123 on a 0 to 1 scale. Low threshold 0.3, high threshold 0.7. Classification SUSPICIOUS.',
    );
    expect(screen.getByText(/LOW 0\.3000 · HIGH 0\.7000/)).toBeInTheDocument();
  });

  it('renders an unavailable score without inventing a numeric score', () => {
    render(<ScoreBar score={null} thresholdLow={0.3} thresholdHigh={0.7} classification="INCONCLUSIVE" />);
    const bar = screen.getByRole('img');
    expect(bar.getAttribute('aria-label')).toBe('No decision score available. Classification INCONCLUSIVE.');
    expect(bar.getAttribute('aria-label')).not.toContain('Decision score');
  });

  it('renders alerts, key values, buttons in loading state and empty states', () => {
    render(
      <div>
        <Alert tone="danger" title="Separate findings only">
          Audio and video results are never merged.
        </Alert>
        <KeyValue label="Model version" value="v1.0.0" mono />
        <Button loading>Saving</Button>
        <EmptyState title="No reports yet" description="Run an analysis first." />
        <Spinner />
      </div>,
    );
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Separate findings only');
    expect(alert).toHaveTextContent('Audio and video results are never merged.');
    expect(screen.getByText('Model version').tagName).toBe('DT');
    expect(screen.getByText('v1.0.0').tagName).toBe('DD');
    const button = screen.getByRole('button', { name: /Saving/i });
    expect(button).toBeDisabled();
    expect(screen.getByText('No reports yet')).toBeInTheDocument();
    expect(screen.getByText('Run an analysis first.')).toBeInTheDocument();
  });
});
