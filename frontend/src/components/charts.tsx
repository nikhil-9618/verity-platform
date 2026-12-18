import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { formatScore } from '../utils/format';

const AXIS = { stroke: '#64748B', fontSize: 10, fontFamily: 'ui-monospace, monospace' } as const;
const GRID = 'rgba(148,163,184,0.10)';
const TOOLTIP_STYLE = {
  background: '#0A101D',
  border: '1px solid #1E293B',
  borderRadius: 10,
  fontSize: 12,
  color: '#E2E8F0',
} as const;

function ChartEmpty({ label }: { label: string }) {
  return (
    <div className="flex h-[220px] items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
      {label}
    </div>
  );
}

export function WaveformChart({
  waveform,
}: {
  waveform?: { buckets?: Array<{ t: number; min: number; max: number }>; duration?: number } | null;
}) {
  const buckets = waveform?.buckets ?? [];
  if (!buckets.length) return <ChartEmpty label="Waveform preview is not available for this recording." />;
  const data = buckets.map((b) => ({ t: Number(b.t.toFixed(2)), min: b.min, max: b.max }));
  return (
    <div className="h-[220px] w-full" role="img" aria-label="Waveform amplitude envelope over time">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={[0, waveform?.duration ?? 'auto']}
            tick={AXIS}
            tickFormatter={(v: number) => `${Number(v).toFixed(1)}s`}
            minTickGap={36}
          />
          <YAxis domain={[-1, 1]} ticks={[-1, -0.5, 0, 0.5, 1]} tick={AXIS} />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            labelFormatter={(v: any) => `t = ${Number(v).toFixed(2)} s`}
            formatter={(value: any, name: any) => [Number(value).toFixed(4), name === 'max' ? 'Peak +' : 'Peak −']}
          />
          <Area type="monotone" dataKey="max" stroke="#22D3EE" strokeWidth={1.2} fill="#22D3EE" fillOpacity={0.16} isAnimationActive={false} />
          <Area type="monotone" dataKey="min" stroke="#2DD4BF" strokeWidth={1.2} fill="#2DD4BF" fillOpacity={0.10} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

const FRAME_COLORS: Record<string, string> = {
  SUSPICIOUS: '#FB7185',
  INCONCLUSIVE: '#FBBF24',
  GENUINE: '#2DD4BF',
  ERROR: '#64748B',
};

export function FrameTimelineChart({
  timeline,
  thresholdLow,
  thresholdHigh,
}: {
  timeline: Array<Record<string, any>>;
  thresholdLow?: number | null;
  thresholdHigh?: number | null;
}) {
  if (!timeline?.length) return <ChartEmpty label="No sampled face frames are available for this video." />;
  const data = timeline.map((entry) => ({
    t: Number(entry.timestamp_seconds ?? 0),
    score: typeof entry.score === 'number' ? entry.score : 0,
    classification: String(entry.classification ?? 'ERROR'),
    face: Boolean(entry.face_detected),
  }));
  const maxT = Math.max(...data.map((d) => d.t), 0.5);
  return (
    <div className="h-[230px] w-full" role="img" aria-label="Sampled face-frame decision scores over video time">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 10, left: -18, bottom: 0 }} barCategoryGap="22%">
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="t" type="number" domain={[0, maxT]} tick={AXIS} tickFormatter={(v: number) => `${v}s`} minTickGap={28} />
          <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tick={AXIS} />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            labelFormatter={(v: any) => `t = ${v} s`}
            formatter={(value: any, _name: any, item: any) => [
              `${formatScore(Number(value))} · ${item?.payload?.classification ?? ''}`,
              'Face-frame score',
            ]}
          />
          {typeof thresholdHigh === 'number' && (
            <ReferenceLine y={thresholdHigh} stroke="#FB7185" strokeDasharray="4 4" label={{ value: 'high', position: 'insideTopRight', fill: '#FB7185', fontSize: 10 }} />
          )}
          {typeof thresholdLow === 'number' && thresholdLow !== thresholdHigh && (
            <ReferenceLine y={thresholdLow} stroke="#FBBF24" strokeDasharray="4 4" label={{ value: 'low', position: 'insideBottomRight', fill: '#FBBF24', fontSize: 10 }} />
          )}
          <Bar dataKey="score" radius={[3, 3, 0, 0]} isAnimationActive={false}>
            {data.map((entry, index) => (
              <Cell key={`cell-${index}`} fill={FRAME_COLORS[entry.classification] ?? '#64748B'} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function RocChart({
  roc,
  color = '#22D3EE',
}: {
  roc?: { fpr?: number[]; tpr?: number[] } | null;
  color?: string;
}) {
  if (!roc?.fpr?.length || !roc?.tpr?.length) return <ChartEmpty label="ROC curve is not available for this model." />;
  const data = roc.fpr.map((fpr, index) => ({
    fpr: Number(fpr),
    tpr: Number(roc.tpr?.[index] ?? 0),
    chance: Number(fpr),
  }));
  return (
    <div className="h-[250px] w-full" role="img" aria-label="Receiver operating characteristic curve">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: -14, bottom: 4 }}>
          <CartesianGrid stroke={GRID} />
          <XAxis dataKey="fpr" type="number" domain={[0, 1]} tick={AXIS} tickFormatter={(v: number) => Number(v).toFixed(1)} label={{ value: 'FPR', position: 'insideBottomRight', offset: -2, fill: '#64748B', fontSize: 10 }} />
          <YAxis domain={[0, 1]} tick={AXIS} tickFormatter={(v: number) => Number(v).toFixed(1)} />
          <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(value: any, name: any) => [Number(value).toFixed(3), name === 'tpr' ? 'TPR' : 'Chance']} labelFormatter={(v: any) => `FPR ${Number(v).toFixed(3)}`} />
          <Line type="monotone" dataKey="chance" stroke="#475569" strokeDasharray="4 4" dot={false} strokeWidth={1} isAnimationActive={false} />
          <Line type="monotone" dataKey="tpr" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
