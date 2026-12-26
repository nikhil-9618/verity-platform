import { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, Info, Mic, MicOff, Radio, ShieldAlert, Square, Video } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, EmptyState, PageHeader, Tabs } from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { getAccessToken, websocketUrl } from '../../services/api';
import { describeMediaError, downsampleTo16k, formatStreamTime, pcm16ToBase64 } from '../../services/mediaCapture';

type Mode = 'audio' | 'video';
type Phase = 'idle' | 'requesting' | 'connecting' | 'live';
type Notice = { tone: 'danger' | 'warning' | 'info' | 'success'; message: string } | null;

interface StreamEvent {
  type: string;
  classification: string;
  score?: number | null;
  provisional?: boolean;
  timestamp_ms?: number;
  window_start_ms?: number;
  latency_ms?: number;
  alert_state?: string;
  sufficient_evidence?: boolean;
  face_detected?: boolean;
  stream?: {
    classification: string;
    sufficient_evidence: boolean;
    face_frames_in_window: number;
    min_face_frames: number;
    median_score: number | null;
    provisional_margin?: number;
    temporal_alert: boolean;
    temporal_note: string;
    total_frames: number;
    window_size: number;
  };
  backpressure_dropped?: number;
  [key: string]: any;
}

const MAX_EVENTS = 80;

export function RealtimeWorkspace() {
  const { user } = useAuth();
  const canStream = user?.role === 'ADMIN' || user?.role === 'ANALYST';
  const [mode, setMode] = useState<Mode>('audio');
  const [consent, setConsent] = useState(false);
  const [running, setRunning] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [notice, setNotice] = useState<Notice>(null);
  const [audioEvents, setAudioEvents] = useState<StreamEvent[]>([]);
  const [videoEvents, setVideoEvents] = useState<StreamEvent[]>([]);
  const [intervalMs, setIntervalMs] = useState(500);
  const [sessionInfo, setSessionInfo] = useState<Record<string, any> | null>(null);

  const cleanupRef = useRef<(() => void) | null>(null);
  const previewRef = useRef<HTMLVideoElement>(null);
  const intervalRef = useRef(intervalMs);
  intervalRef.current = intervalMs;

  useEffect(
    () => () => {
      cleanupRef.current?.();
      cleanupRef.current = null;
    },
    [],
  );

  const stopStream = useCallback(() => {
    cleanupRef.current?.();
    cleanupRef.current = null;
    setRunning(false);
    setPhase('idle');
    setNotice({ tone: 'info', message: 'Live stream stopped. No recording was stored.' });
  }, []);

  const startStream = async () => {
    if (!canStream) {
      setNotice({ tone: 'danger', message: 'Viewer accounts cannot start live capture.' });
      return;
    }
    if (!consent) {
      setNotice({ tone: 'warning', message: 'Confirm consent before starting live capture.' });
      return;
    }
    const token = getAccessToken();
    if (!token) {
      setNotice({ tone: 'danger', message: 'Your access token is missing. Sign in again.' });
      return;
    }
    setNotice(null);
    setSessionInfo(null);
    if (mode === 'audio') setAudioEvents([]);
    else setVideoEvents([]);
    setPhase('requesting');
    setRunning(true);

    let cleaned = false;
    let closedByUs = false;
    let stream: MediaStream | null = null;
    let ws: WebSocket | null = null;
    let audioCtx: AudioContext | null = null;
    let source: MediaStreamAudioSourceNode | null = null;
    let processor: ScriptProcessorNode | null = null;
    let gain: GainNode | null = null;
    let timer: number | null = null;
    let captureVideo: HTMLVideoElement | null = null;

    const cleanup = () => {
      if (cleaned) return;
      cleaned = true;
      closedByUs = true;
      if (timer != null) window.clearInterval(timer);
      timer = null;
      if (processor) {
        processor.onaudioprocess = null;
        try {
          processor.disconnect();
        } catch {
          /* ignore */
        }
      }
      try {
        source?.disconnect();
        gain?.disconnect();
      } catch {
        /* ignore */
      }
      try {
        stream?.getTracks().forEach((track) => track.stop());
      } catch {
        /* ignore */
      }
      if (audioCtx) void audioCtx.close().catch(() => undefined);
      if (captureVideo) {
        captureVideo.pause();
        captureVideo.srcObject = null;
      }
      if (previewRef.current) {
        previewRef.current.pause();
        previewRef.current.srcObject = null;
      }
      if (ws) {
        ws.onmessage = null;
        ws.onclose = null;
        ws.onerror = null;
        try {
          if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) ws.close(1000);
        } catch {
          /* ignore */
        }
      }
      ws = null;
    };
    cleanupRef.current = cleanup;

    try {
      if (mode === 'audio') {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false },
          video: false,
        });
      } else {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 15, max: 30 } },
          audio: false,
        });
      }
      if (cleaned) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      setPhase('connecting');

      const socket = new WebSocket(websocketUrl(`/realtime/${mode}`));
      ws = socket;
      const startedAt = performance.now();

      socket.onmessage = (event: MessageEvent) => {
        if (cleaned) return;
        let data: StreamEvent;
        try {
          data = JSON.parse(String(event.data));
        } catch {
          return;
        }
        if (data.type === 'ready') {
          setSessionInfo(data);
          setPhase('live');
          return;
        }
        if (data.type === 'error') {
          setNotice({ tone: 'danger', message: String(data.message ?? 'The live session reported an error.') });
          return;
        }
        if (data.type === 'backpressure') {
          setNotice({ tone: 'warning', message: String(data.message ?? 'The connection is slower than the stream. Some items were dropped.') });
          return;
        }
        if (data.type === 'audio_result') {
          setAudioEvents((prev) => [data, ...prev].slice(0, MAX_EVENTS));
        } else if (data.type === 'video_result') {
          setVideoEvents((prev) => [data, ...prev].slice(0, MAX_EVENTS));
        }
      };
      socket.onerror = () => {
        if (!cleaned) setNotice({ tone: 'danger', message: 'Live connection error. Check that the API server is reachable.' });
      };
      socket.onclose = (event) => {
        if (closedByUs) return;
        cleanup();
        cleanupRef.current = null;
        setRunning(false);
        setPhase('idle');
        if (event.code !== 1000) {
          setNotice((prev) => prev ?? { tone: 'warning', message: `Live session closed (code ${event.code}).` });
        }
      };

      await new Promise<void>((resolve, reject) => {
        const timeout = window.setTimeout(() => reject(new Error('Timed out while connecting to the live endpoint.')), 8000);
        const onOpen = () => {
          window.clearTimeout(timeout);
          resolve();
        };
        const onError = () => {
          window.clearTimeout(timeout);
          reject(new Error('Could not open the live WebSocket connection.'));
        };
        socket.addEventListener('open', onOpen, { once: true });
        socket.addEventListener('error', onError, { once: true });
      });
      if (cleaned) return;

      socket.send(JSON.stringify({ type: 'start', token, consent: true, mode }));

      if (mode === 'audio') {
        const AudioCtor: typeof AudioContext = window.AudioContext || (window as any).webkitAudioContext;
        audioCtx = new AudioCtor();
        await audioCtx.resume().catch(() => undefined);
        source = audioCtx.createMediaStreamSource(stream);
        processor = audioCtx.createScriptProcessor(4096, 1, 1);
        gain = audioCtx.createGain();
        gain.gain.value = 0;
        let rolling = new Float32Array(0);
        let sinceSend = 0;
        const sampleRate = audioCtx.sampleRate;
        processor.onaudioprocess = (audioEvent: AudioProcessingEvent) => {
          if (cleaned || !ws || ws.readyState !== WebSocket.OPEN || ws.bufferedAmount > 1_500_000) return;
          const input = audioEvent.inputBuffer.getChannelData(0);
          const combined = new Float32Array(rolling.length + input.length);
          combined.set(rolling);
          combined.set(input, rolling.length);
          const keep = Math.floor(sampleRate * 3);
          rolling = combined.length > keep ? combined.slice(combined.length - keep) : combined;
          sinceSend += input.length;
          const windowSamples = Math.floor(sampleRate * 2);
          const sendEvery = Math.floor(sampleRate * 1);
          if (sinceSend >= sendEvery && rolling.length >= windowSamples) {
            sinceSend %= sendEvery;
            const windowAudio = rolling.slice(rolling.length - windowSamples);
            const pcm = downsampleTo16k(windowAudio, sampleRate);
            ws.send(
              JSON.stringify({
                type: 'audio',
                timestamp_ms: Math.round(performance.now() - startedAt),
                sample_rate: 16000,
                pcm16_base64: pcm16ToBase64(pcm),
              }),
            );
          }
        };
        source.connect(processor);
        processor.connect(gain);
        gain.connect(audioCtx.destination);
      } else {
        if (previewRef.current) {
          previewRef.current.srcObject = stream;
          void previewRef.current.play().catch(() => undefined);
        }
        captureVideo = document.createElement('video');
        captureVideo.muted = true;
        captureVideo.playsInline = true;
        captureVideo.srcObject = stream;
        await captureVideo.play().catch(() => undefined);
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d');
        const sendFrame = () => {
          if (cleaned || !ws || !captureVideo || ws.readyState !== WebSocket.OPEN || ws.bufferedAmount > 1_000_000) return;
          const vw = captureVideo.videoWidth;
          const vh = captureVideo.videoHeight;
          if (!vw || !vh || !ctx) return;
          const scale = Math.min(1, 960 / vw);
          canvas.width = Math.round(vw * scale);
          canvas.height = Math.round(vh * scale);
          ctx.drawImage(captureVideo, 0, 0, canvas.width, canvas.height);
          const encoded = canvas.toDataURL('image/jpeg', 0.85).split(',')[1];
          if (!encoded) return;
          ws.send(
            JSON.stringify({
              type: 'video_frame',
              timestamp_ms: Math.round(performance.now() - startedAt),
              image_base64: encoded,
            }),
          );
        };
        timer = window.setInterval(sendFrame, intervalRef.current);
        window.setTimeout(sendFrame, 350);
      }
    } catch (error) {
      cleanup();
      cleanupRef.current = null;
      setRunning(false);
      setPhase('idle');
      const raw = error instanceof Error ? error.message : '';
      setNotice({
        tone: 'danger',
        message: raw.includes('live') || raw.includes('Timed out') ? raw : describeMediaError(error, mode),
      });
    }
  };

  const events = mode === 'audio' ? audioEvents : videoEvents;
  const latest = events[0] ?? null;
  const latencies = events.map((e) => e.latency_ms).filter((v): v is number => typeof v === 'number');
  const avgLatency = latencies.length ? latencies.reduce((a, b) => a + b, 0) / Math.min(latencies.length, 10) : null;

  const changeMode = (next: string) => {
    if (running) return;
    setMode(next as Mode);
    setNotice(null);
    setConsent(false);
    setSessionInfo(null);
  };

  const liveVideoSummary = latest?.stream?.sufficient_evidence ? latest.stream.classification : 'INCONCLUSIVE';
  const liveAudioSummary = latest?.classification ?? null;

  return (
    <div className="space-y-3">
      <PageHeader
        kicker="Provisional live pipeline"
        title="Live monitor"
        description="Analyze short live windows from your microphone or camera. Results are provisional, processed in memory, and never recorded or stored."
        actions={
          <div className={running ? 'pointer-events-none opacity-50' : ''} aria-disabled={running}>
            <Tabs
              tabs={[
                { id: 'audio', label: 'Live audio', icon: Mic },
                { id: 'video', label: 'Live video', icon: Video },
              ]}
              active={mode}
              onChange={changeMode}
            />
          </div>
        }
      />

      <Alert tone="warning" title="Live findings are provisional">
        Short windows and single frames cannot prove manipulation. Live media is processed in memory and is not stored. Only session statistics are audited.
      </Alert>

      {!canStream && (
        <Alert tone="info" title="Read-only role">
          Your Viewer account can inspect this page but cannot start live capture. An Analyst or Admin account is required.
        </Alert>
      )}

      {notice && (
        <Alert tone={notice.tone} title={notice.tone === 'danger' ? 'Live session problem' : notice.tone === 'warning' ? 'Live session notice' : undefined}>
          {notice.message}
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1.05fr]">
        <Card>
          <CardHeader
            kicker="Capture controls"
            title={mode === 'audio' ? 'Microphone stream' : 'Camera stream'}
            icon={mode === 'audio' ? Mic : Camera}
            description={
              mode === 'audio'
                ? 'Audio is resampled in your browser to 16 kHz mono PCM and sent as overlapping 2-second windows.'
                : 'Frames are captured every interval at up to 960 px, JPEG-encoded in your browser and sent for face detection and scoring.'
            }
          />
          <div className="space-y-4 p-5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge value={phase === 'live' ? 'PROVISIONAL' : phase === 'idle' ? 'NEUTRAL' : 'QUEUED'} label={phase === 'idle' ? 'IDLE' : phase === 'live' ? 'LIVE · PROVISIONAL' : phase === 'requesting' ? 'REQUESTING DEVICE' : 'CONNECTING'} />
              {sessionInfo?.model && (
                <>
                  <Badge value={String(sessionInfo.model.architecture ?? 'MODEL')} tone="CYAN" dot={false} />
                  <Badge value={String(sessionInfo.model.model_status ?? 'UNKNOWN')} />
                </>
              )}
              {running && <span className="ml-1 font-mono text-[10px] uppercase tracking-wide text-slate-500">Stream active</span>}
            </div>

            {mode === 'video' && (
              <div className="overflow-hidden rounded-xl border border-slate-800 bg-black">
                <video ref={previewRef} muted playsInline className="aspect-video w-full object-cover" aria-label="Live camera preview (local only)" />
              </div>
            )}

            {mode === 'video' && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="frame-interval" className="field-label">
                    Frame send interval
                  </label>
                  <select
                    id="frame-interval"
                    className="select"
                    value={intervalMs}
                    disabled={running}
                    onChange={(event) => setIntervalMs(Number(event.target.value))}
                  >
                    <option value={500}>2 frames / second (500 ms)</option>
                    <option value={750}>~1.3 frames / second (750 ms)</option>
                    <option value={1000}>1 frame / second (1000 ms)</option>
                  </select>
                </div>
                <div className="rounded-lg border border-slate-800 bg-ink-950/40 px-3 py-2 text-[11px] leading-relaxed text-slate-400">
                  Stream-level result starts after {Number(sessionInfo?.min_face_frames_for_stream_result ?? 5)} scored face frames. Preview stays on this device.
                </div>
              </div>
            )}

            <label htmlFor="realtime-consent" className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-800 bg-ink-950/40 p-3.5 text-xs leading-relaxed text-slate-300">
              <input
                id="realtime-consent"
                type="checkbox"
                className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-ink-950 accent-cyan-400"
                checked={consent}
                disabled={running || !canStream}
                onChange={(event) => setConsent(event.target.checked)}
              />
              <span>
                I consent to live {mode === 'audio' ? 'microphone' : 'camera'} analysis for this session. I understand that{' '}
                {mode === 'audio' ? 'short audio windows' : 'sampled video frames'} are processed by the server in memory, that no recording is stored, and that
                the results are provisional.
              </span>
            </label>

            <div className="flex flex-wrap items-center gap-3">
              {running ? (
                <Button variant="danger" icon={Square} onClick={stopStream}>
                  Stop live session
                </Button>
              ) : (
                <Button icon={mode === 'audio' ? Mic : Video} onClick={() => void startStream()} disabled={!canStream || !consent}>
                  Start live {mode} analysis
                </Button>
              )}
              {running && (
                <span className="text-xs text-slate-400">
                  {phase === 'live' ? 'Streaming. Leave this tab open while capture is active.' : 'Waiting for device and secure connection…'}
                </span>
              )}
            </div>
            <p className="flex items-start gap-2 text-[11px] leading-relaxed text-slate-500">
              {mode === 'audio' ? <MicOff className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> : <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />}
              Authentication uses the access token inside the encrypted WebSocket start message, never a URL parameter. Stopping or closing this page ends device capture.
            </p>
          </div>
        </Card>

        <Card>
          <CardHeader
            kicker="Rolling assessment"
            title="Latest live finding"
            icon={Radio}
            description="The newest window or frame. Provisional labels are intentionally conservative; check the recent events table for context."
          />
          <div className="space-y-4 p-5">
            {!latest ? (
              <EmptyState
                icon={Radio}
                title={running ? 'Waiting for the first result…' : 'No live session running'}
                description={
                  running
                    ? mode === 'audio'
                      ? 'Send about two seconds of speech. The first window is sent after one second of buffered audio.'
                      : 'Allow camera access and face the camera. The first frame result arrives after the frame is processed.'
                    : 'Enable consent and start a session to stream provisional results here. Nothing is recorded.'
                }
              />
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="panel-soft p-4">
                    <p className="kicker">Provisional stream label</p>
                    <div className="mt-2 flex items-center gap-2">
                      <Badge
                        value={mode === 'audio' ? liveAudioSummary ?? 'INCONCLUSIVE' : liveVideoSummary}
                        className="px-2.5 py-1 text-[11px]"
                      />
                      <Badge value="PROVISIONAL" />
                    </div>
                    <p className="mt-2 font-mono text-[11px] text-slate-500">
                      {mode === 'audio'
                        ? `Window ${Number(latest.window_seconds ?? 2).toFixed(1)} s ending at ${formatStreamTime(latest.timestamp_ms)}`
                        : `${latest.stream?.face_frames_in_window ?? 0} / ${latest.stream?.min_face_frames ?? 5} face frames collected`}
                    </p>
                    <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
                      A live score within {(Number(latest.provisional_margin ?? sessionInfo?.provisional_margin ?? 0.2) * 100).toFixed(0)}% of the model threshold
                      stays INCONCLUSIVE. Live capture differs from the calibration corpus, so this live view is conservative. Use file analysis for a verdict.
                    </p>
                  </div>
                  <div className="panel-soft p-4">
                    <p className="kicker">{mode === 'audio' ? 'Window score' : 'Face-frame score'}</p>
                    <p className="mt-2 font-mono text-2xl font-semibold text-white">
                      {typeof latest.score === 'number' ? latest.score.toFixed(4) : '—'}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-slate-500">
                      Latency {latest.latency_ms != null ? `${Number(latest.latency_ms).toFixed(0)} ms` : '—'}
                      {mode === 'video' && latest.stream?.median_score != null ? ` · median ${Number(latest.stream.median_score).toFixed(4)}` : ''}
                    </p>
                  </div>
                </div>
                {mode === 'video' && (
                  <div className="rounded-xl border border-slate-800 bg-ink-950/40 p-3.5 text-xs leading-relaxed text-slate-400">
                    <span className="font-medium text-slate-200">Rolling window: </span>
                    {latest.stream?.sufficient_evidence
                      ? `Stream label ${latest.stream.classification} from ${latest.stream.face_frames_in_window} face ${latest.stream.face_frames_in_window === 1 ? 'frame' : 'frames'} in the last ${latest.stream.window_size}.`
                      : `Collecting face-frame evidence (${latest.stream?.face_frames_in_window ?? 0} of ${latest.stream?.min_face_frames ?? 5}). Until then the stream label stays INCONCLUSIVE.`}
                    {latest.stream?.temporal_alert && (
                      <p className="mt-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-amber-100">{latest.stream.temporal_note}</p>
                    )}
                  </div>
                )}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="panel-soft px-3 py-2.5">
                    <p className="kicker">Processed</p>
                    <p className="mt-1 font-mono text-lg text-white">{events.length}</p>
                  </div>
                  <div className="panel-soft px-3 py-2.5">
                    <p className="kicker">Avg latency</p>
                    <p className="mt-1 font-mono text-lg text-white">{avgLatency != null ? `${avgLatency.toFixed(0)} ms` : '—'}</p>
                  </div>
                  <div className="panel-soft px-3 py-2.5">
                    <p className="kicker">Model</p>
                    <p className="mt-1 truncate font-mono text-xs text-slate-200" title={String(sessionInfo?.model?.architecture ?? latest.architecture ?? '—')}>
                      {String(sessionInfo?.model?.architecture ?? latest.architecture ?? '—')}
                    </p>
                  </div>
                  <div className="panel-soft px-3 py-2.5">
                    <p className="kicker">Stored media</p>
                    <p className="mt-1 font-mono text-xs text-emerald-300">None</p>
                  </div>
                </div>
                <p className="flex items-start gap-2 text-[11px] leading-relaxed text-slate-500">
                  <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                  {latest.reason ?? 'Short live windows are sensitive to background noise, compression and partial speech. Use file analysis for a full recording.'}
                </p>
              </>
            )}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          kicker="Session log"
          title={`Recent live ${mode} events`}
          icon={Radio}
          description="Newest first, capped at 80 events in memory. This table is cleared on reload and is not persisted."
          actions={
            <Button size="sm" variant="ghost" disabled={running || events.length === 0} onClick={() => (mode === 'audio' ? setAudioEvents([]) : setVideoEvents([]))}>
              Clear table
            </Button>
          }
        />
        <div className="p-5">
          {events.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 px-4 py-8 text-center text-xs text-slate-500">
              Live events will appear here during a session.
            </div>
          ) : (
            <div className="table-shell max-h-[380px] overflow-y-auto">
              <table className="data-table min-w-[720px]">
                <thead className="sticky top-0 z-10">
                  <tr>
                    <th>Time</th>
                    <th>{mode === 'audio' ? 'Window' : 'Frame'}</th>
                    <th>Provisional label</th>
                    <th>Score</th>
                    <th>Evidence</th>
                    <th>Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((event, index) => (
                    <tr key={`${event.timestamp_ms ?? index}-${index}`}>
                      <td className="whitespace-nowrap font-mono text-xs text-cyan-200">{formatStreamTime(event.timestamp_ms)}</td>
                      <td className="font-mono text-xs text-slate-400">
                        {mode === 'audio'
                          ? `${formatStreamTime(event.window_start_ms)} – ${formatStreamTime(event.timestamp_ms)}`
                          : `frame ${event.frame_index ?? '—'}`}
                      </td>
                      <td>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge value={mode === 'audio' ? event.classification : event.stream?.sufficient_evidence ? event.stream.classification : event.classification} />
                          {mode === 'video' && !event.face_detected && <Badge value="NO FACE" tone="NEUTRAL" dot={false} />}
                          {mode === 'video' && event.stream?.temporal_alert && <Badge value="JUMP ALERT" tone="REVIEW" />}
                        </div>
                      </td>
                      <td className="font-mono text-xs">{typeof event.score === 'number' ? event.score.toFixed(4) : '—'}</td>
                      <td className="whitespace-nowrap text-xs text-slate-400">
                        {mode === 'audio'
                          ? '1 window'
                          : `${event.stream?.face_frames_in_window ?? 0} face ${event.stream?.face_frames_in_window === 1 ? 'frame' : 'frames'}${event.face_detected ? '' : ' · no face'}`}
                      </td>
                      <td className="whitespace-nowrap font-mono text-xs text-slate-400">{event.latency_ms != null ? `${Number(event.latency_ms).toFixed(0)} ms` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
