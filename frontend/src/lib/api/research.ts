import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import type {
  DocumentOut, GapUpdate, LiteratureOut, Passage, ReferenceOut, ResearchGap, RunCreate, RunOut, SearchIn, SearchOut,
  SourceAdd, SourceOut, SourceUpdate,
} from "@/lib/types";

export const researchApi = {
  search: (projectId: string, body: SearchIn) => api.post<SearchOut>(`/projects/${projectId}/search`, body),
  sources: (projectId: string, included?: boolean) =>
    api.get<SourceOut[]>(`/projects/${projectId}/sources`, { query: { included } }),
  addSource: (projectId: string, body: SourceAdd) => api.post<SourceOut>(`/projects/${projectId}/sources`, body),
  updateSource: (sourceId: string, body: SourceUpdate) => api.patch<SourceOut>(`/sources/${sourceId}`, body),
  deleteSource: (sourceId: string) => api.del(`/sources/${sourceId}`),
  passages: (sourceId: string, limit = 50) => api.get<Passage[]>(`/sources/${sourceId}/passages`, { query: { limit } }),
  referenceFromSource: (sourceId: string) => api.post<ReferenceOut>(`/sources/${sourceId}/reference`),
  documents: (projectId: string) => api.get<DocumentOut[]>(`/projects/${projectId}/documents`),
  upload: (projectId: string, file: File, opts: { isStyleReference: boolean; styleConsent: boolean }) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("is_style_reference", String(opts.isStyleReference));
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
  return useQuery({
    queryKey: qk.projects.documents(projectId),
    queryFn: () => researchApi.documents(projectId),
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
      mutationFn: ({ file, isStyleReference, styleConsent }: { file: File; isStyleReference: boolean; styleConsent: boolean }) =>
        researchApi.upload(projectId, file, { isStyleReference, styleConsent }),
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

export function useLiterature(projectId: string) {
  return useQuery({ queryKey: qk.projects.literature(projectId), queryFn: () => researchApi.literature(projectId) });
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
