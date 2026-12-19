import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, BarChart3, Cpu, Database, RefreshCw, ShieldAlert } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { RocChart } from '../components/charts';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, KeyValue, LoadingPanel, PageHeader } from '../components/ui';
import { api, errorMessage } from '../services/api';
import type { MetricsBlock, ModelEntry, ModelsPayload } from '../types';
import { formatDateTime, formatPercent, formatScore, prettyLabel } from '../utils/format';

const ARCH_LABELS: Record<string, string> = {
  aasist: 'AASIST',
  cnn_logmel: 'CNN Log-Mel',
  rawnet2: 'RawNet2',
  xception: 'XceptionNet',
  efficientnet_b0: 'EfficientNet-B0',
  cnn_lstm: 'Temporal CNN-LSTM',
};

const ARCH_COLORS: Record<string, string> = {
  aasist: '#2563eb',
  cnn_logmel: '#d97706',
  rawnet2: '#A3E635',
  xception: '#A78BFA',
  efficientnet_b0: '#e11d48',
  cnn_lstm: '#0d9488',
};

const TOOLTIP_STYLE = { background: '#ffffff', border: '1px solid #e5e7eb', borderRadius: 6, fontSize: 12, color: '#1f2937' } as const;

function archLabel(architecture: string): string {
  return ARCH_LABELS[architecture] ?? prettyLabel(architecture);
}

function MetricTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-ink-950/50 px-3 py-2">
      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-slate-500">{label}</p>
      <p className="mt-0.5 font-mono text-sm text-slate-100">{value}</p>
    </div>
  );
}

function MetricsBlockView({ title, block }: { title: string; block?: MetricsBlock | null }) {
  if (!block) {
    return (
      <div className="rounded-xl border border-dashed border-slate-800 p-4 text-xs text-slate-500">
        {title}: metrics are not available for this split.
      </div>
    );
  }
  const cm = block.confusion_matrix;
  return (
    <div className="space-y-3 rounded-xl border border-slate-800 bg-ink-950/30 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="kicker">{title}</p>
        <span className="font-mono text-[10px] text-slate-500">{block.samples} samples · threshold {formatScore(block.threshold)}</span>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <MetricTile label="Accuracy" value={Number(block.accuracy).toFixed(3)} />
        <MetricTile label="Precision" value={Number(block.precision).toFixed(3)} />
        <MetricTile label="Recall" value={Number(block.recall).toFixed(3)} />
        <MetricTile label="F1" value={Number(block.f1).toFixed(3)} />
        <MetricTile label="ROC-AUC" value={Number(block.roc_auc).toFixed(3)} />
        <MetricTile label="EER ↓" value={formatPercent(block.eer, 2)} />
        <MetricTile label="FAR ↓" value={formatPercent(block.far, 2)} />
        <MetricTile label="FRR ↓" value={formatPercent(block.frr, 2)} />
        <MetricTile label="Avg precision" value={Number(block.average_precision).toFixed(3)} />
      </div>
      <div>
        <p className="mb-1.5 font-mono text-[9px] uppercase tracking-[0.14em] text-slate-500">Confusion matrix (positive class = manipulated)</p>
        <div className="grid max-w-sm grid-cols-2 gap-1.5 font-mono text-[11px]">
          <div className="rounded-md border border-emerald-500/25 bg-emerald-500/[0.06] px-2.5 py-2 text-emerald-200">
            TN <span className="float-right text-white">{cm.tn}</span>
          </div>
          <div className="rounded-md border border-amber-500/25 bg-amber-500/[0.06] px-2.5 py-2 text-amber-200">
            FP <span className="float-right text-white">{cm.fp}</span>
          </div>
          <div className="rounded-md border border-amber-500/25 bg-amber-500/[0.06] px-2.5 py-2 text-amber-200">
            FN <span className="float-right text-white">{cm.fn}</span>
          </div>
          <div className="rounded-md border border-emerald-500/25 bg-emerald-500/[0.06] px-2.5 py-2 text-emerald-200">
            TP <span className="float-right text-white">{cm.tp}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function ModelCard({ entry, isDefault }: { entry: ModelEntry; isDefault: boolean }) {
  const available = Boolean(entry.weights_present) && entry.status !== 'NOT_AVAILABLE';
  const upstream = entry.upstream_reported?.results as Array<Record<string, any>> | undefined;
  const calibration = entry.calibration ?? {};

  if (!available) {
    return (
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p className="kicker">Architecture implemented · weights not bundled</p>
            <h3 className="mt-1 text-base font-semibold text-white">{archLabel(entry.architecture)}</h3>
          </div>
          <Badge value={entry.status ?? 'NOT_AVAILABLE'} label="Not available" />
        </div>
        <p className="mt-3 text-xs leading-relaxed text-slate-400">
          No trained weights or metadata artifact is present for this architecture in this build. It cannot be selected for analysis. The model code exists in the
          repository for reproducible training when licensed datasets are available.
        </p>
        <p className="mt-2 font-mono text-[10px] uppercase tracking-wider text-slate-600">architecture: {entry.architecture}</p>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        kicker={entry.media_type === 'audio' ? 'Audio pipeline' : 'Video pipeline'}
        title={archLabel(entry.architecture)}
        icon={Cpu}
        description={entry.model_version ? `Version ${entry.model_version}` : undefined}
        actions={
          <>
            {isDefault && <Badge value="DEFAULT" tone="CYAN" />}
            <Badge value={entry.status ?? 'UNKNOWN'} />
          </>
        }
      />
      <div className="space-y-4 p-5">
        <div className="space-y-2 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
          <p className="text-xs leading-relaxed text-slate-300">
            <span className="font-medium text-slate-100">Dataset: </span>
            {entry.dataset ?? 'Not recorded.'}
          </p>
          {entry.metrics_scope && <p className="text-[11px] leading-relaxed text-slate-400">{entry.metrics_scope}</p>}
          {entry.split_policy && <p className="font-mono text-[10px] text-slate-500">Split policy: {entry.split_policy}</p>}
          {entry.notes && <p className="text-[11px] leading-relaxed text-slate-400">{entry.notes}</p>}
        </div>

        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <KeyValue label="Low threshold" value={formatScore(entry.threshold_low)} mono />
          <KeyValue label="High threshold" value={formatScore(entry.threshold_high)} mono />
          <KeyValue label="Temperature" value={entry.temperature != null ? Number(entry.temperature).toFixed(4) : '—'} mono />
          <KeyValue label="Calibration" value={prettyLabel(calibration.calibration_method ?? '—')} />
          <KeyValue label="Score meaning" value={entry.score_is_calibrated_probability ? 'Calibrated probability' : 'Calibrated decision score'} />
          <KeyValue label="Trained" value={typeof entry.trained_at === 'string' && entry.trained_at.includes('T') ? formatDateTime(entry.trained_at) : prettyLabel(entry.trained_at ?? '—')} />
          {entry.aggregation && <KeyValue label="Aggregation" value={prettyLabel(entry.aggregation)} />}
          {calibration.target_far != null && <KeyValue label="Calibration target" value={`FAR ${formatPercent(calibration.target_far, 0)} / FRR ${formatPercent(calibration.target_frr, 0)}`} />}
        </dl>

        <div className="grid gap-4 xl:grid-cols-2">
          <MetricsBlockView title="Validation split" block={entry.validation_metrics} />
          <MetricsBlockView title="Held-out test split" block={entry.test_metrics} />
        </div>

        {entry.frame_level_test_metrics && (
          <div className="grid gap-4 xl:grid-cols-2">
            <MetricsBlockView title="Frame-level test split (supplementary)" block={entry.frame_level_test_metrics as MetricsBlock} />
            {entry.frame_level_validation_metrics && (
              <MetricsBlockView title="Frame-level validation split (supplementary)" block={entry.frame_level_validation_metrics as MetricsBlock} />
            )}
          </div>
        )}

        {upstream && upstream.length > 0 && (
          <div>
            <p className="kicker mb-2">Upstream reported results · not measured in this workspace</p>
            <div className="table-shell">
              <table className="data-table min-w-[520px]">
                <thead>
                  <tr>
                    <th>Dataset</th>
                    <th>Relation</th>
                    <th>EER (upstream reported)</th>
                    <th>Trials</th>
                  </tr>
                </thead>
                <tbody>
                  {upstream.map((row) => (
                    <tr key={String(row.dataset)}>
                      <td className="font-mono text-xs text-slate-200">{row.dataset}</td>
                      <td className="text-xs text-slate-400">{prettyLabel(String(row.relation ?? '—'))}</td>
                      <td className="font-mono text-xs text-slate-100">{row.eer_percent != null ? `${Number(row.eer_percent).toFixed(2)}%` : '—'}</td>
                      <td className="font-mono text-xs text-slate-400">{row.n_trials != null ? Number(row.n_trials).toLocaleString() : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{entry.upstream_reported?.evaluation_protocol}</p>
            <p className="mt-1 break-words font-mono text-[10px] text-slate-600">Source: {entry.upstream_reported?.source}</p>
          </div>
        )}

        {Array.isArray(entry.limitations) && entry.limitations.length > 0 && (
          <div>
            <p className="kicker mb-2">Limitations</p>
            <ul className="space-y-1.5 text-xs leading-relaxed text-slate-400">
              {entry.limitations.map((item, index) => (
                <li key={index} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-500" aria-hidden />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}

export function ModelsPage({ embedded = false }: { embedded?: boolean } = {}) {
  const [models, setModels] = useState<ModelsPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [rocKey, setRocKey] = useState('');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get<ModelsPayload>('/models');
      setModels(data);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const audioEntries = models?.audio ?? [];
  const videoEntries = models?.video ?? [];
  const rocCandidates = useMemo(
    () =>
      [...audioEntries.map((e) => ({ ...e, key: `audio:${e.architecture}` })), ...videoEntries.map((e) => ({ ...e, key: `video:${e.architecture}` }))].filter(
        (e) => Boolean(e.test_metrics?.roc?.fpr?.length),
      ),
    [audioEntries, videoEntries],
  );

  useEffect(() => {
    if (rocCandidates.length === 0) return;
    if (!rocCandidates.some((c) => c.key === rocKey)) {
      const preferred = rocCandidates.find((c) => c.architecture === models?.defaults.audio) ?? rocCandidates[0];
      setRocKey(preferred.key);
    }
  }, [rocCandidates, rocKey, models]);

  if (loading && !models) return <LoadingPanel label="Loading model performance metadata…" />;

  const compared = [
    ...audioEntries.map((e) => ({ ...e, media: 'audio' })),
    ...videoEntries.map((e) => ({ ...e, media: 'video' })),
  ].filter((e) => e.test_metrics);
  const comparedNames = compared.map((e) => `${archLabel(e.architecture)}`);
  const metricKeys: Array<{ key: keyof MetricsBlock; label: string }> = [
    { key: 'accuracy', label: 'Accuracy' },
    { key: 'precision', label: 'Precision' },
    { key: 'recall', label: 'Recall' },
    { key: 'f1', label: 'F1' },
    { key: 'roc_auc', label: 'ROC-AUC' },
  ];
  const comparisonData = metricKeys.map(({ key, label }) => {
    const row: Record<string, any> = { metric: label };
    compared.forEach((entry, index) => {
      row[comparedNames[index]] = Number((entry.test_metrics as MetricsBlock)[key] ?? 0);
    });
    return row;
  });
  const selectedRoc = rocCandidates.find((c) => c.key === rocKey) ?? rocCandidates[0] ?? null;

  return (
    <div className="space-y-4">
      {!embedded ? (
        <PageHeader
          kicker="Evidence about the models"
          title="Model performance"
          description="Measured metrics come from model metadata files written during training and calibration. Each number is shown with its split, threshold and scope."
          actions={
            <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
              Refresh
            </Button>
          }
        />
      ) : (
        <div className="flex justify-end">
          <Button variant="secondary" size="sm" icon={RefreshCw} onClick={() => void load()} loading={loading}>
            Refresh
          </Button>
        </div>
      )}

      {error && (
        <Alert tone="danger" title="Could not load model metadata">
          {error}
        </Alert>
      )}

      {models && (
        <>
          <Alert tone="warning" title="These are development calibration results, not benchmark validation">
            The real benchmark datasets (ASVspoof 2019/2021, WaveFake, FaceForensics++, Celeb-DF, DFDC, WildDeepfake) are not installed in this workspace. Local
            metrics below use a small development calibration corpus. The AASIST card also lists published upstream cross-dataset results, clearly marked as not measured
            here. Do not present these metrics as operational accuracy.
          </Alert>

          <Alert tone="info" title="Strict pipeline separation">
            {models.separation_policy}
          </Alert>

          <div className="grid gap-5 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader
                kicker="Held-out test split"
                title="Metric comparison across available models"
                icon={BarChart3}
                description="Higher is better for the five metrics shown. EER, FAR and FRR are reported per model below because lower is better for them. Audio and video models are not directly comparable tasks."
              />
              <div className="p-4">
                {compared.length === 0 ? (
                  <EmptyState icon={BarChart3} title="No measured test metrics" description="No model metadata with test metrics is available." />
                ) : (
                  <div className="h-[300px] w-full" role="img" aria-label="Grouped bar chart comparing held-out test metrics across available models">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={comparisonData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }} barGap={4}>
                        <CartesianGrid stroke="rgba(148,163,184,0.10)" vertical={false} />
                        <XAxis dataKey="metric" tick={{ fill: '#94A3B8', fontSize: 11 }} axisLine={{ stroke: '#334155' }} tickLine={false} />
                        <YAxis domain={[0, 1]} tick={{ fill: '#6b7280', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(value: any, name: any) => [Number(value).toFixed(3), name]} cursor={{ fill: 'rgba(148,163,184,0.06)' }} />
                        <Legend wrapperStyle={{ fontSize: 11, color: '#94A3B8' }} />
                        {compared.map((entry, index) => (
                          <Bar key={comparedNames[index]} dataKey={comparedNames[index]} fill={ARCH_COLORS[entry.architecture] ?? '#94A3B8'} radius={[3, 3, 0, 0]} isAnimationActive={false} />
                        ))}
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </Card>

            <Card>
              <CardHeader
                kicker="Operating points"
                title="EER on held-out test"
                icon={ShieldAlert}
                description="Equal error rate (lower is better). Dev-corpus test splits are tiny; read the sample count with each number."
              />
              <div className="space-y-2.5 p-5">
                {compared.map((entry) => (
                  <div key={`${entry.media}:${entry.architecture}`} className="flex items-center justify-between gap-3 rounded-xl border border-slate-800 bg-ink-950/40 px-3.5 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">{archLabel(entry.architecture)}</p>
                      <p className="font-mono text-[10px] uppercase tracking-wider text-slate-500">{entry.media} · {entry.test_metrics?.samples ?? 0} samples</p>
                    </div>
                    <span className="font-mono text-lg font-semibold" style={{ color: ARCH_COLORS[entry.architecture] ?? '#1f2937' }}>
                      {formatPercent(entry.test_metrics?.eer, 2)}
                    </span>
                  </div>
                ))}
                {compared.length === 0 && <p className="text-xs text-slate-500">No test metrics available.</p>}
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader
              kicker="ROC curves"
              title="Discrimination across thresholds"
              icon={BarChart3}
              description="Receiver operating characteristic on the held-out development test split. The dashed diagonal is chance."
              actions={
                <div className="flex flex-wrap gap-1.5">
                  {rocCandidates.map((candidate) => (
                    <button
                      key={candidate.key}
                      type="button"
                      onClick={() => setRocKey(candidate.key)}
                      className={
                        candidate.key === selectedRoc?.key
                          ? 'rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1.5 text-xs font-medium text-cyan-200'
                          : 'rounded-lg border border-slate-800 bg-ink-950/50 px-2.5 py-1.5 text-xs text-slate-400 transition hover:border-slate-600 hover:text-slate-200'
                      }
                    >
                      {archLabel(candidate.architecture)}
                    </button>
                  ))}
                </div>
              }
            />
            <div className="grid gap-5 p-5 lg:grid-cols-[1.1fr_0.9fr]">
              <div>
                {selectedRoc ? (
                  <RocChart roc={selectedRoc.test_metrics?.roc} color={ARCH_COLORS[selectedRoc.architecture] ?? '#2563eb'} />
                ) : (
                  <EmptyState icon={BarChart3} title="No ROC data" description="No model metadata includes an ROC curve." />
                )}
              </div>
              {selectedRoc && (
                <div className="space-y-3 rounded-xl border border-slate-800 bg-ink-950/40 p-4">
                  <div>
                    <p className="kicker">Selected curve</p>
                    <p className="mt-1 text-base font-semibold text-white">{archLabel(selectedRoc.architecture)}</p>
                    <p className="mt-0.5 font-mono text-[11px] text-slate-500">{selectedRoc.model_version}</p>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <MetricTile label="ROC-AUC (test)" value={Number(selectedRoc.test_metrics?.roc_auc ?? 0).toFixed(3)} />
                    <MetricTile label="Avg precision" value={Number(selectedRoc.test_metrics?.average_precision ?? 0).toFixed(3)} />
                    <MetricTile label="EER" value={formatPercent(selectedRoc.test_metrics?.eer, 2)} />
                    <MetricTile label="Samples" value={String(selectedRoc.test_metrics?.samples ?? '—')} />
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-400">{selectedRoc.metrics_scope}</p>
                </div>
              )}
            </div>
          </Card>

          <section aria-label="Audio models" className="space-y-3">
            <div>
              <div className="kicker">Audio pipeline</div>
              <h2 className="text-lg font-semibold text-white">Audio model cards</h2>
            </div>
            <div className="grid gap-5 2xl:grid-cols-2">
              {audioEntries.map((entry) => (
                <ModelCard key={`audio-${entry.architecture}`} entry={{ ...entry, media_type: 'audio' }} isDefault={entry.architecture === models.defaults.audio} />
              ))}
            </div>
          </section>

          <section aria-label="Video models" className="space-y-3">
            <div>
              <div className="kicker">Video pipeline</div>
              <h2 className="text-lg font-semibold text-white">Video model cards</h2>
            </div>
            <div className="grid gap-5 2xl:grid-cols-2">
              {videoEntries.map((entry) => (
                <ModelCard key={`video-${entry.architecture}`} entry={{ ...entry, media_type: 'video' }} isDefault={entry.architecture === models.defaults.video} />
              ))}
            </div>
          </section>

          <Card>
            <CardHeader
              kicker="Data availability"
              title="Benchmark datasets"
              icon={Database}
              description="Status recorded by the repository. Benchmark datasets need licences, access agreements or large downloads, so they are not bundled."
            />
            <div className="grid gap-3 p-5 sm:grid-cols-2 xl:grid-cols-3">
              {Object.entries(models.datasets ?? {}).map(([name, status]) => {
                const unavailable = /not installed|not present|unavailable|requires/i.test(String(status));
                return (
                  <div key={name} className="rounded-xl border border-slate-800 bg-ink-950/40 p-4">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-mono text-xs uppercase tracking-wider text-slate-200">{name.replace(/_/g, ' ')}</p>
                      <Badge value={unavailable ? 'NOT AVAILABLE' : 'AVAILABLE'} tone={unavailable ? 'NOT_AVAILABLE' : 'CYAN'} />
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-400">{String(status)}</p>
                  </div>
                );
              })}
            </div>
            <div className="border-t border-slate-800/70 px-5 py-3 text-[11px] leading-relaxed text-slate-500">
              To evaluate on a licensed benchmark, prepare the dataset using the scripts in <span className="font-mono text-slate-400">scripts/</span> and follow the
              evaluation documentation. Development calibration metrics in this build cannot be compared with published benchmark numbers. See the{' '}
              <Link to="/settings" className="text-cyan-300 hover:text-cyan-200">security and privacy settings</Link> for data-handling controls.
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
