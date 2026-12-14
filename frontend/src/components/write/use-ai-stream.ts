"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { streamSectionAI } from "@/lib/api/ai";
import { errorMessage } from "@/lib/api-client";
import type { AIAction, AIProposal, StreamSource } from "@/lib/types";

export type StreamPhase = "idle" | "streaming" | "proposal" | "error" | "stopped";

export interface StreamState {
  phase: StreamPhase;
  step: string | null;
  sources: StreamSource[];
  text: string;
  proposal: AIProposal | null;
  error: string | null;
}

const INITIAL: StreamState = { phase: "idle", step: null, sources: [], text: "", proposal: null, error: null };

/** Drives one streaming AI request at a time; Stop aborts the underlying fetch. */
export function useAIStream() {
  const [state, setState] = useState<StreamState>(INITIAL);
  const abortRef = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState((s) => (s.phase === "streaming" ? { ...s, phase: "stopped", step: null } : s));
  }, []);

  const reset = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState(INITIAL);
  }, []);

  const start = useCallback(async (sectionId: string, body: { action: AIAction; instructions?: string | null; selection?: string | null }) => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setState({ ...INITIAL, phase: "streaming", step: "starting" });
    try {
      await streamSectionAI(
        sectionId,
        body,
        {
          onStatus: (step) => setState((s) => ({ ...s, step })),
          onSources: (sources) => setState((s) => ({ ...s, sources })),
          onToken: (chunk) => setState((s) => ({ ...s, text: s.text + chunk })),
          onProposal: (proposal) => setState((s) => ({ ...s, phase: "proposal", step: null, proposal })),
          onError: (message) => setState((s) => ({ ...s, phase: "error", step: null, error: message })),
        },
        ctrl.signal,
      );
    } catch (e) {
      if (ctrl.signal.aborted) return;
      setState((s) => ({ ...s, phase: "error", step: null, error: errorMessage(e) }));
    } finally {
      if (abortRef.current === ctrl) abortRef.current = null;
    }
  }, []);

  useEffect(() => () => abortRef.current?.abort(), []);

  return { state, start, stop, reset };
}
