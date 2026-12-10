import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { api, ApiClientError } from '../api';
import type { SessionMetadata, StepInfo } from '../types';
import { PIPELINE_STEPS, RAW_STAGE } from '../types';
import { STAGE_LABELS } from '../utils/stageLabels';

const SESSION_KEY = 'eeg_session_id';
const ROUTE_KEY = 'eeg_last_route';

interface SessionContextValue {
  sessionId: string | null;
  metadata: SessionMetadata | null;
  steps: StepInfo[];
  badChannels: string[];
  sessionRestoreError: string | null;
  setSession: (id: string, meta: SessionMetadata, bad?: unknown) => void;
  refreshSteps: () => Promise<void>;
  refreshInfo: () => Promise<void>;
  clearSession: () => void;
  viewStage: string;
  setViewStage: (s: string) => void;
  selectedChannels: string[];
  setSelectedChannels: (ch: string[]) => void;
  signalStart: number;
  setSignalStart: (t: number) => void;
  signalDuration: number;
  setSignalDuration: (d: number) => void;
  compareOpen: boolean;
  setCompareOpen: (o: boolean) => void;
  availableStages: { id: string; label: string }[];
  epochedStageIds: Set<string>;
  restoring: boolean;
}

const SessionContext = createContext<SessionContextValue | null>(null);

function normalizeBad(bad?: unknown): string[] {
  if (!bad) return [];
  if (Array.isArray(bad)) {
    return bad
      .map((b) => (typeof b === 'string' ? b : (b as { channel?: string }).channel))
      .filter(Boolean) as string[];
  }
  return [];
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [metadata, setMetadata] = useState<SessionMetadata | null>(null);
  const [steps, setSteps] = useState<StepInfo[]>([]);
  const [badChannels, setBadChannels] = useState<string[]>([]);
  const [viewStage, setViewStage] = useState(RAW_STAGE);
  const [selectedChannels, setSelectedChannels] = useState<string[]>([]);
  const [signalStart, setSignalStart] = useState(0);
  const [signalDuration, setSignalDuration] = useState(10);
  const [compareOpen, setCompareOpen] = useState(false);
  const [sessionRestoreError, setSessionRestoreError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(true);

  const setSession = useCallback((id: string, meta: SessionMetadata, bad?: unknown) => {
    setSessionId(id);
    setMetadata(meta);
    setBadChannels(normalizeBad(bad ?? meta.bad_channels));
    const defaultCh = meta.channel_names
      .filter((c) => !(meta.non_eeg_channels ?? []).includes(c))
      .slice(0, 4);
    setSelectedChannels(defaultCh.length ? defaultCh : meta.channel_names.slice(0, 4));
    setViewStage(RAW_STAGE);
    setSignalStart(0);
    setSignalDuration(Math.min(10, meta.duration_s));
    sessionStorage.setItem(SESSION_KEY, id);
    setSessionRestoreError(null);
  }, []);

  const refreshSteps = useCallback(async () => {
    if (!sessionId) return;
    const { steps: s } = await api.steps(sessionId);
    setSteps(s);
  }, [sessionId]);

  const refreshInfo = useCallback(async () => {
    if (!sessionId) return;
    const info = await api.sessionInfo(sessionId);
    setMetadata(info);
    setBadChannels(normalizeBad(info.bad_channels));
  }, [sessionId]);

  const clearSession = useCallback(() => {
    setSessionId(null);
    setMetadata(null);
    setSteps([]);
    setBadChannels([]);
    setViewStage(RAW_STAGE);
    setSelectedChannels([]);
    sessionStorage.removeItem(SESSION_KEY);
    sessionStorage.removeItem(ROUTE_KEY);
  }, []);

  useEffect(() => {
    const stored = sessionStorage.getItem(SESSION_KEY);
    if (!stored) {
      setRestoring(false);
      return;
    }
    (async () => {
      try {
        const info = await api.sessionInfo(stored);
        setSessionId(stored);
        setMetadata(info);
        setBadChannels(normalizeBad(info.bad_channels));
        const { steps: s } = await api.steps(stored);
        setSteps(s);
        if (selectedChannels.length === 0) {
          const defaultCh = info.channel_names
            .filter((c) => !(info.non_eeg_channels ?? []).includes(c))
            .slice(0, 4);
          setSelectedChannels(defaultCh.length ? defaultCh : info.channel_names.slice(0, 4));
        }
        setSignalDuration(Math.min(10, info.duration_s));
      } catch (e) {
        sessionStorage.removeItem(SESSION_KEY);
        setSessionId(null);
        setMetadata(null);
        setSteps([]);
        if (e instanceof ApiClientError) {
          setSessionRestoreError('Your previous session expired. Please load data again.');
        }
      } finally {
        setRestoring(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- restore once on mount
  }, []);

  const availableStages = useMemo(() => {
    const list = [{ id: RAW_STAGE, label: STAGE_LABELS[RAW_STAGE] }];
    for (const step of PIPELINE_STEPS) {
      const s = steps.find((x) => x.step === step);
      if (s?.status === 'done' && s.snapshot) {
        list.push({ id: step, label: STAGE_LABELS[step] ?? step });
      }
    }
    return list;
  }, [steps]);

  const epochedStageIds = useMemo(() => {
    const ids = new Set<string>();
    for (const s of steps) {
      if (s.status === 'done' && (s.snapshot?.epoch_count ?? 0) > 0) {
        ids.add(s.step);
      }
    }
    return ids;
  }, [steps]);

  useEffect(() => {
    if (!availableStages.some((s) => s.id === viewStage)) {
      setViewStage(availableStages[availableStages.length - 1]?.id ?? RAW_STAGE);
    }
  }, [availableStages, viewStage]);

  const value = useMemo(
    () => ({
      sessionId,
      metadata,
      steps,
      badChannels,
      sessionRestoreError,
      setSession,
      refreshSteps,
      refreshInfo,
      clearSession,
      viewStage,
      setViewStage,
      selectedChannels,
      setSelectedChannels,
      signalStart,
      setSignalStart,
      signalDuration,
      setSignalDuration,
      compareOpen,
      setCompareOpen,
      availableStages,
      epochedStageIds,
      restoring,
    }),
    [
      sessionId,
      metadata,
      steps,
      badChannels,
      sessionRestoreError,
      setSession,
      refreshSteps,
      refreshInfo,
      clearSession,
      viewStage,
      selectedChannels,
      signalStart,
      signalDuration,
      compareOpen,
      availableStages,
      epochedStageIds,
      restoring,
    ],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('useSession outside provider');
  return ctx;
}