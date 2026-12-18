import { useEffect, useRef } from 'react';

const STOPS: Array<[number, [number, number, number]]> = [
  [0.0, [5, 10, 22]],
  [0.25, [12, 45, 82]],
  [0.5, [14, 116, 134]],
  [0.72, [34, 197, 180]],
  [0.88, [250, 204, 21]],
  [1.0, [251, 113, 133]],
];

function colorFor(value: number): [number, number, number] {
  const v = Math.min(1, Math.max(0, value));
  for (let i = 1; i < STOPS.length; i += 1) {
    if (v <= STOPS[i][0]) {
      const [p0, c0] = STOPS[i - 1];
      const [p1, c1] = STOPS[i];
      const t = (v - p0) / (p1 - p0 || 1);
      return [
        Math.round(c0[0] + (c1[0] - c0[0]) * t),
        Math.round(c0[1] + (c1[1] - c0[1]) * t),
        Math.round(c0[2] + (c1[2] - c0[2]) * t),
      ];
    }
  }
  return STOPS[STOPS.length - 1][1];
}

export function Spectrogram({
  values,
  durationSeconds,
  suspiciousWindows = [],
}: {
  values?: number[][] | null;
  durationSeconds?: number | null;
  suspiciousWindows?: Array<{ start: number; end: number }>;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !values?.length || !values[0]?.length) return;
    const rows = values.length;
    const cols = values[0].length;
    canvas.width = cols;
    canvas.height = rows;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const image = ctx.createImageData(cols, rows);
    for (let r = 0; r < rows; r += 1) {
      // Draw low frequencies at the bottom.
      const sourceRow = rows - 1 - r;
      for (let c = 0; c < cols; c += 1) {
        const [red, green, blue] = colorFor(Number(values[sourceRow]?.[c] ?? 0));
        const offset = (r * cols + c) * 4;
        image.data[offset] = red;
        image.data[offset + 1] = green;
        image.data[offset + 2] = blue;
        image.data[offset + 3] = 255;
      }
    }
    ctx.putImageData(image, 0, 0);
  }, [values]);

  if (!values?.length || !values[0]?.length) {
    return (
      <div className="flex h-[220px] items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
        Spectrogram data is not available for this recording.
      </div>
    );
  }

  const duration = Math.max(0.01, Number(durationSeconds ?? 1));
  return (
    <div>
      <div className="relative overflow-hidden rounded-xl border border-slate-800 bg-ink-950">
        <canvas ref={canvasRef} className="block h-[220px] w-full [image-rendering:auto]" role="img" aria-label="Log-Mel spectrogram of the analyzed audio with suspicious windows marked" />
        {suspiciousWindows.map((w, index) => (
          <div
            key={`${w.start}-${w.end}-${index}`}
            className="pointer-events-none absolute inset-y-0 border-x border-rose-300/80 bg-rose-400/15"
            style={{ left: `${(w.start / duration) * 100}%`, width: `${Math.max(0.5, ((w.end - w.start) / duration) * 100)}%` }}
            title={`Suspicious window ${w.start.toFixed(2)}s – ${w.end.toFixed(2)}s`}
          />
        ))}
      </div>
      <div className="mt-2 flex justify-between font-mono text-[10px] text-slate-500">
        <span>0.0 s · low frequency</span>
        <span className="text-slate-400">Log-Mel energy · normalized per recording</span>
        <span>{duration.toFixed(2)} s · high frequency</span>
      </div>
    </div>
  );
}
