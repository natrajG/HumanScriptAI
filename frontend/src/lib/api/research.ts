import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import type {
  DocumentOut, DraftPreview, DraftSection, GapUpdate, LiteratureOut, Passage, ReferenceOut, ResearchGap, RunCreate, RunOut, SearchIn, SearchOut,
  ChatMode, SourceAdd, SourceMessage, SourceOut, SourceSet, SourceUpdate,
} from "@/lib/types";

export interface OutlineApproval {
  plan_fields: string[];
  guidance_keys: string[];
  additions: Record<string, string>;
}

export const researchApi = {
  notebook: (id: string) => api.get<{ sets: SourceSet[]; notes: SourceMessage[] }>(`/projects/${id}/notebook`),
  createSet: (id: string, body: Omit<SourceSet, "id">) => api.post<SourceSet>(`/projects/${id}/notebook/sets`, body),
  thread: (id: string, thread: string) => api.get<SourceMessage[]>(`/projects/${id}/notebook/threads/${thread}`),
  ask: (id: string, thread: string, body: { question: string; mode: ChatMode; note_ids: string[] }) =>
    api.post<SourceMessage>(`/projects/${id}/notebook/threads/${thread}`, body),
  saveNote: (id: string, message: string) => api.post<SourceMessage>(`/projects/${id}/notebook/notes/${message}`),
  appendBrief: (id: string, section_id: string, note_ids: string[]) =>
    api.post<void>(`/projects/${id}/notebook/brief`, { section_id, note_ids }),
  evidencePdf: (id: string, document: string) => api.blob(`/projects/${id}/notebook/pdf/${document}`),
  applyOutline: (projectId: string, runId: string, changes: OutlineApproval) =>
    api.post<void>(`/projects/${projectId}/outline/${runId}/apply`, changes),
  search: (projectId: string, body: SearchIn) => api.post<SearchOut>(`/projects/${projectId}/search`, body),
  sources: (projectId: string, included?: boolean) =>
    api.get<SourceOut[]>(`/projects/${projectId}/sources`, { query: { included } }),
  similar: (projectId: string, sourceId: string) =>
    api.get<{ source_id: string; similarity: number }[]>(`/projects/${projectId}/sources/${sourceId}/similar`),
  addSource: (projectId: string, body: SourceAdd) => api.post<SourceOut>(`/projects/${projectId}/sources`, body),
  updateSource: (sourceId: string, body: SourceUpdate) => api.patch<SourceOut>(`/sources/${sourceId}`, body),
  deleteSource: (sourceId: string) => api.del(`/sources/${sourceId}`),
  passages: (sourceId: string, limit = 50) => api.get<Passage[]>(`/sources/${sourceId}/passages`, { query: { limit } }),
  referenceFromSource: (sourceId: string) => api.post<ReferenceOut>(`/sources/${sourceId}/reference`),
  documents: (projectId: string) => api.get<DocumentOut[]>(`/projects/${projectId}/documents`),
  draftOriginal: (id: string, doc: string) => api.blob(`/projects/${id}/drafts/${doc}/original`),
  draftPreview: (id: string, doc: string) => api.get<DraftPreview>(`/projects/${id}/drafts/${doc}/preview`),
  importDraft: (id: string, doc: string, sections: DraftSection[]) =>
    api.post<{ section_ids: string[] }>(`/projects/${id}/drafts/${doc}/import`, { sections }),
  upload: (projectId: string, file: File, opts: { purpose: DocumentOut["purpose"]; styleConsent: boolean }) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("purpose", opts.purpose);
    fd.append("is_style_reference", String(opts.purpose === "style"));
    fd.append("style_consent", String(opts.styleConsent));
    return api.post<DocumentOut>(`/projects/${projectId}/documents`, fd);
  },
  deleteDocument: (documentId: string) => api.del(`/documents/${documentId}`),
  reprocessDocument: (documentId: string) => api.post<DocumentOut>(`/documents/${documentId}/reprocess`),
  createRun: (projectId: string, body: RunCreate) => api.post<RunOut>(`/projects/${projectId}/runs`, body),
  runs: (projectId: string, workflow?: string, limit = 20) =>
    api.get<RunOut[]>(`/projects/${projectId}/runs`, { query: { workflow, limit } }),
  run: (runId: string) => api.get<RunOut>(`/runs/${runId}`),
  literature: (projectId: string) => api.get<LiteratureOut>(`/projects/${projectId}/literature`),
  updateGap: (projectId: string, index: number, body: GapUpdate) =>
    api.patch<ResearchGap>(`/projects/${projectId}/gaps/${index}`, body),
};

export const RUN_TERMINAL = new Set(["succeeded", "failed"]);

export function useSearch(projectId: string) {
  return useMutation({ mutationFn: (body: SearchIn) => researchApi.search(projectId, body) });
}

export function useSources(projectId: string) {
  return useQuery({ queryKey: qk.projects.sources(projectId), queryFn: () => researchApi.sources(projectId) });
}

export function useSourceMutations(projectId: string) {
  const qc = useQueryClient();
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: qk.projects.sources(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.literature(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.list() });
  };
  return {
    add: useMutation({ mutationFn: (b: SourceAdd) => researchApi.addSource(projectId, b), onSuccess: invalidate }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: SourceUpdate }) => researchApi.updateSource(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => researchApi.deleteSource(id), onSuccess: invalidate }),
    toReference: useMutation({
      mutationFn: (id: string) => researchApi.referenceFromSource(id),
      onSuccess: () => qc.invalidateQueries({ queryKey: qk.projects.references(projectId) }),
    }),
  };
}

export function usePassages(sourceId: string | undefined) {
  return useQuery({ queryKey: qk.passages(sourceId ?? ""), queryFn: () => researchApi.passages(sourceId!), enabled: !!sourceId });
}

export function useDocuments(projectId: string) {
  const qc = useQueryClient();
  const queryKey = qk.projects.documents(projectId);
  return useQuery({
    queryKey,
    queryFn: async () => {
      const previous = qc.getQueryData<DocumentOut[]>(queryKey);
      const docs = await researchApi.documents(projectId);
      const ready = docs.filter((d) => d.source_id && d.status === "ready" &&
        !previous?.some((old) => old.id === d.id && old.status === "ready"));
      if (ready.length) qc.invalidateQueries({ queryKey: qk.projects.sources(projectId) });
      for (const doc of ready) {
        if (doc.source_id) qc.invalidateQueries({ queryKey: qk.passages(doc.source_id) });
      }
      return docs;
    },
    refetchInterval: (q) =>
      (q.state.data ?? []).some((d) => d.status === "pending" || d.status === "processing") ? 2500 : false,
  });
}

export function useDocumentMutations(projectId: string) {
  const qc = useQueryClient();
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: qk.projects.documents(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.detail(projectId) });
  };
  return {
    upload: useMutation({
      mutationFn: ({ file, ...opts }: { file: File; purpose: DocumentOut["purpose"]; styleConsent: boolean }) =>
        researchApi.upload(projectId, file, opts),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => researchApi.deleteDocument(id), onSuccess: invalidate }),
    reprocess: useMutation({ mutationFn: (id: string) => researchApi.reprocessDocument(id), onSuccess: invalidate }),
  };
}

export function useRuns(projectId: string, workflow?: string) {
  return useQuery({
    queryKey: qk.projects.runs(projectId, workflow),
    queryFn: () => researchApi.runs(projectId, workflow),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => !RUN_TERMINAL.has(r.status)) ? 4000 : false),
  });
}

/** Poll a workflow run every 2s until it succeeds or fails. */
export function useRun(runId: string | null | undefined, onDone?: (run: RunOut) => void) {
  const query = useQuery({
    queryKey: qk.run(runId ?? ""),
    queryFn: () => researchApi.run(runId!),
    enabled: !!runId,
    refetchInterval: (q) => (q.state.data && RUN_TERMINAL.has(q.state.data.status) ? false : 2000),
  });
  const status = query.data?.status;
  useEffect(() => {
    if (query.data && status && RUN_TERMINAL.has(status)) onDone?.(query.data);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, query.data?.id]);
  return query;
}

export function useCreateRun(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RunCreate) => researchApi.createRun(projectId, body),
    onSuccess: (run) => {
      qc.setQueryData(qk.run(run.id), run);
      qc.invalidateQueries({ queryKey: ["projects", projectId, "runs"] });
    },
  });
}

export function useLiterature(projectId: string, enabled = true) {
  return useQuery({ queryKey: qk.projects.literature(projectId), queryFn: () => researchApi.literature(projectId), enabled });
}

export function useUpdateGap(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ index, body }: { index: number; body: GapUpdate }) => researchApi.updateGap(projectId, index, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.projects.literature(projectId) });
      qc.invalidateQueries({ queryKey: qk.projects.detail(projectId) });
    },
  });
}
