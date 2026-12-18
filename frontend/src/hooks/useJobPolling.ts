import { useCallback, useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../services/api';
import type { AnalysisJobDetail } from '../types';

const ACTIVE_STATUSES = new Set(['QUEUED', 'RUNNING']);

export function useJobPolling(initialJobId: number | null) {
  const [job, setJob] = useState<AnalysisJobDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runRef = useRef(0);

  const load = useCallback(async (id: number) => {
    const run = ++runRef.current;
    setLoading(true);
    setError(null);
    try {
      let detail = await api.get<AnalysisJobDetail>(`/analysis/${id}`);
      if (run !== runRef.current) return;
      setJob(detail);
      setLoading(false);
      let attempts = 0;
      while (ACTIVE_STATUSES.has(detail.status) && run === runRef.current && attempts < 300) {
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        if (run !== runRef.current) return;
        detail = await api.get<AnalysisJobDetail>(`/analysis/${id}`);
        if (run !== runRef.current) return;
        setJob(detail);
        attempts += 1;
      }
      if (run === runRef.current && ACTIVE_STATUSES.has(detail.status)) {
        setError('The analysis is still running. Use Refresh to check again.');
      }
    } catch (err) {
      if (run === runRef.current) {
        setError(errorMessage(err));
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (initialJobId != null) {
      void load(initialJobId);
    } else {
      runRef.current += 1;
      setJob(null);
      setError(null);
      setLoading(false);
    }
    return () => {
      runRef.current += 1;
    };
  }, [initialJobId, load]);

  const reset = useCallback(() => {
    runRef.current += 1;
    setJob(null);
    setError(null);
    setLoading(false);
  }, []);

  return { job, loading, error, load, reset };
}
