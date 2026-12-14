import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import { parseSSEData, readSSE } from "@/lib/sse";
import type {
  AIDecisionIn, AILogOut, AIProposal, AIWriteIn, AnalyzeIn, CitationSuggestionsOut, QualityReport, RefineIn,
  RefineOut, ReviewOut, StreamSource, TechnicalReviewOut,
} from "@/lib/types";

export const aiApi = {
  analyze: (body: AnalyzeIn, signal?: AbortSignal) => api.post<QualityReport>("/quality/analyze", body, { signal }),
  refine: (body: RefineIn) => api.post<RefineOut>("/ai/refine", body),
  decision: (logId: string, body: AIDecisionIn) => api.post<AILogOut>(`/ai-logs/${logId}/decision`, body),
  technicalReview: (sectionId: string) => api.post<TechnicalReviewOut>(`/sections/${sectionId}/ai/technical-review`),
  citationSuggestions: (sectionId: string) =>
    api.post<CitationSuggestionsOut>(`/sections/${sectionId}/ai/citation-suggestions`),
  sectionReview: (sectionId: string) => api.post<ReviewOut>(`/sections/${sectionId}/review`),
  logs: (projectId: string, limit = 200) => api.get<AILogOut[]>(`/projects/${projectId}/ai-logs`, { query: { limit } }),
  extractRefineText: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post<{ filename: string; text: string; word_count: number; truncated: boolean }>("/ai/refine/extract-text", fd);
  },
};

export interface StreamHandlers {
  onStatus?: (step: string) => void;
  onSources?: (sources: StreamSource[]) => void;
  onToken?: (chunk: string) => void;
  onProposal?: (p: AIProposal) => void;
  onError?: (message: string) => void;
}

/**
 * POST /sections/{id}/ai/stream (SSE). Uses fetch + ReadableStream so the Authorization header and an
 * AbortController (Stop button) can be used. Resolves when the stream ends.
 */
export async function streamSectionAI(sectionId: string, body: AIWriteIn, handlers: StreamHandlers, signal: AbortSignal) {
  const res = await api.raw("POST", `/sections/${sectionId}/ai/stream`, {
    body,
    signal,
    headers: { Accept: "text/event-stream" },
  });
  if (!res.body) throw new Error("Streaming is not supported by this browser");
  let finished = false;
  for await (const msg of readSSE(res.body, signal)) {
    switch (msg.event) {
      case "status":
        handlers.onStatus?.(parseSSEData<{ step: string }>(msg.data).step);
        break;
      case "sources":
        handlers.onSources?.(parseSSEData<StreamSource[]>(msg.data) ?? []);
        break;
      case "token": {
        const chunk = parseSSEData<string>(msg.data);
        handlers.onToken?.(typeof chunk === "string" ? chunk : String(chunk));
        break;
      }
      case "proposal":
        finished = true;
        handlers.onProposal?.(parseSSEData<AIProposal>(msg.data));
        break;
      case "error":
        finished = true;
        handlers.onError?.(parseSSEData<{ message: string }>(msg.data).message ?? "Generation failed");
        break;
      default:
        break;
    }
  }
  if (!finished && !signal.aborted) handlers.onError?.("The stream ended before a proposal was produced.");
}

export function useAIDecision(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ logId, decision }: { logId: string; decision: AIDecisionIn["decision"] }) => aiApi.decision(logId, { decision }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.projects.transparency(projectId) }),
  });
}

export function useRefine() {
  return useMutation({ mutationFn: aiApi.refine });
}

export function useExtractRefineText() {
  return useMutation({ mutationFn: (file: File) => aiApi.extractRefineText(file) });
}

export function useTechnicalReview() {
  return useMutation({ mutationFn: (sectionId: string) => aiApi.technicalReview(sectionId) });
}

export function useCitationSuggestions(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sectionId: string) => aiApi.citationSuggestions(sectionId),
    // Suggestions may create references from library sources
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.projects.references(projectId) }),
  });
}

export function useSectionReview(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sectionId: string) => aiApi.sectionReview(sectionId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects", projectId, "reviews"] }),
  });
}
