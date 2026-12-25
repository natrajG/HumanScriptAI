import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import type {
  AuthorIn, AuthorOut, AuthorUpdate, CommentIn, CommentOut, CommentUpdate, ProjectCreate, ProjectOut,
  ProjectSummary, ProjectUpdate, ReorderIn, SectionCreate, SectionOut, SectionUpdate, VersionOut,
} from "@/lib/types";

export const projectsApi = {
  list: () => api.get<ProjectSummary[]>("/projects"),
  get: (id: string) => api.get<ProjectOut>(`/projects/${id}`),
  create: (body: ProjectCreate) => api.post<ProjectOut>("/projects", body),
  update: (id: string, body: ProjectUpdate) => api.patch<ProjectOut>(`/projects/${id}`, body),
  remove: (id: string) => api.del(`/projects/${id}`),
  role: (id: string) => api.get<{ role: string | null }>(`/projects/${id}/role`),
  authors: (id: string) => api.get<AuthorOut[]>(`/projects/${id}/authors`),
  addAuthor: (id: string, body: AuthorIn) => api.post<AuthorOut>(`/projects/${id}/authors`, body),
  updateAuthor: (id: string, authorId: string, body: AuthorUpdate) =>
    api.patch<AuthorOut>(`/projects/${id}/authors/${authorId}`, body),
  removeAuthor: (id: string, authorId: string) => api.del(`/projects/${id}/authors/${authorId}`),
  sections: (id: string) => api.get<SectionOut[]>(`/projects/${id}/sections`),
  createSection: (id: string, body: SectionCreate) => api.post<SectionOut>(`/projects/${id}/sections`, body),
  reorderSections: (id: string, body: ReorderIn) =>
    api.post<SectionOut[]>(`/projects/${id}/sections/reorder`, body),
  getSection: (sectionId: string) => api.get<SectionOut>(`/sections/${sectionId}`),
  updateSection: (sectionId: string, body: SectionUpdate) => api.patch<SectionOut>(`/sections/${sectionId}`, body),
  decideFinding: (sectionId: string, reviewId: string, index: number, decision: "accept" | "reject", version: number) =>
    api.post<SectionOut>(`/sections/${sectionId}/reviews/${reviewId}/findings/${index}/${decision}`,
      undefined, { query: { base_version: version } }),
  deleteSection: (sectionId: string) => api.del(`/sections/${sectionId}`),
  versions: (sectionId: string) => api.get<VersionOut[]>(`/sections/${sectionId}/versions`),
  version: (sectionId: string, versionId: string) => api.get<VersionOut>(`/sections/${sectionId}/versions/${versionId}`),
  restoreVersion: (sectionId: string, versionId: string) =>
    api.post<SectionOut>(`/sections/${sectionId}/versions/${versionId}/restore`),
  comments: (id: string, sectionId?: string) =>
    api.get<CommentOut[]>(`/projects/${id}/comments`, { query: { section_id: sectionId } }),
  addComment: (id: string, body: CommentIn) => api.post<CommentOut>(`/projects/${id}/comments`, body),
  updateComment: (commentId: string, body: CommentUpdate) => api.patch<CommentOut>(`/comments/${commentId}`, body),
  deleteComment: (commentId: string) => api.del(`/comments/${commentId}`),
};

// ------------------------------------------------------------------ projects
export function useProjects() {
  return useQuery({ queryKey: qk.projects.list(), queryFn: projectsApi.list });
}

export function useProject(id: string | undefined) {
  return useQuery({ queryKey: qk.projects.detail(id ?? ""), queryFn: () => projectsApi.get(id!), enabled: !!id });
}

export function useProjectRole(id: string | undefined) {
  return useQuery({ queryKey: qk.projects.role(id ?? ""), queryFn: () => projectsApi.role(id!), enabled: !!id, staleTime: 60_000 });
}

export function useCreateProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: projectsApi.create,
    onSuccess: (p) => {
      qc.setQueryData(qk.projects.detail(p.id), p);
      qc.invalidateQueries({ queryKey: qk.projects.list() });
      qc.invalidateQueries({ queryKey: qk.dashboard });
    },
  });
}

export function useUpdateProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ProjectUpdate) => projectsApi.update(id, body),
    onSuccess: (p) => {
      qc.setQueryData(qk.projects.detail(id), p);
      qc.invalidateQueries({ queryKey: qk.projects.literature(id) });
      qc.invalidateQueries({ queryKey: qk.projects.list() });
    },
  });
}

export function useDeleteProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => projectsApi.remove(id),
    onSuccess: (_d, id) => {
      qc.removeQueries({ queryKey: qk.projects.detail(id) });
      qc.invalidateQueries({ queryKey: qk.projects.list() });
      qc.invalidateQueries({ queryKey: qk.dashboard });
    },
  });
}

// ------------------------------------------------------------------ authors
export function useAuthors(id: string) {
  return useQuery({ queryKey: qk.projects.authors(id), queryFn: () => projectsApi.authors(id) });
}

export function useAuthorMutations(id: string) {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: qk.projects.authors(id) });
  return {
    add: useMutation({ mutationFn: (b: AuthorIn) => projectsApi.addAuthor(id, b), onSuccess: invalidate }),
    update: useMutation({
      mutationFn: ({ authorId, body }: { authorId: string; body: AuthorUpdate }) => projectsApi.updateAuthor(id, authorId, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (authorId: string) => projectsApi.removeAuthor(id, authorId), onSuccess: invalidate }),
  };
}

// ------------------------------------------------------------------ sections
export function useSections(projectId: string | undefined) {
  return useQuery({
    queryKey: qk.projects.sections(projectId ?? ""),
    queryFn: () => projectsApi.sections(projectId!),
    enabled: !!projectId,
  });
}

export function useSectionMutations(projectId: string) {
  const qc = useQueryClient();
  const key = qk.projects.sections(projectId);
  const invalidatePreview = () => {
    qc.invalidateQueries({ queryKey: qk.projects.assets(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "markdown") });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "latex") });
  };
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: qk.projects.list() });
    invalidatePreview();
  };
  return {
    create: useMutation({ mutationFn: (b: SectionCreate) => projectsApi.createSection(projectId, b), onSuccess: invalidate }),
    reorder: useMutation({
      mutationFn: (body: ReorderIn) => projectsApi.reorderSections(projectId, body),
      onSuccess: (rows) => {
        qc.setQueryData(key, rows);
        invalidatePreview();
      },
      onError: invalidate,
    }),
    remove: useMutation({ mutationFn: (sectionId: string) => projectsApi.deleteSection(sectionId), onSuccess: invalidate }),
    /** Metadata updates (title, guidance, notes, status, target). Content saves go through useSectionSave. */
    update: useMutation({
      mutationFn: ({ sectionId, body }: { sectionId: string; body: SectionUpdate }) => projectsApi.updateSection(sectionId, body),
      onSuccess: (sec) => mergeSection(qc, projectId, sec),
    }),
  };
}

export function mergeSection(qc: ReturnType<typeof useQueryClient>, projectId: string, sec: SectionOut) {
  qc.setQueryData<SectionOut[]>(qk.projects.sections(projectId), (prev) =>
    prev ? prev.map((s) => (s.id === sec.id ? { ...s, ...sec } : s)) : prev,
  );
  qc.setQueryData(qk.section(sec.id), sec);
}

// ------------------------------------------------------------------ versions
export function useVersions(sectionId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: qk.versions(sectionId ?? ""),
    queryFn: () => projectsApi.versions(sectionId!),
    enabled: !!sectionId && enabled,
  });
}

export function useVersion(sectionId: string | undefined, versionId: string | undefined) {
  return useQuery({
    queryKey: qk.version(sectionId ?? "", versionId ?? ""),
    queryFn: () => projectsApi.version(sectionId!, versionId!),
    enabled: !!sectionId && !!versionId,
  });
}

export function useRestoreVersion(projectId: string, sectionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (versionId: string) => projectsApi.restoreVersion(sectionId, versionId),
    onSuccess: (sec) => {
      mergeSection(qc, projectId, sec);
      qc.invalidateQueries({ queryKey: qk.projects.assets(projectId) });
      qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "markdown") });
      qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "latex") });
      qc.invalidateQueries({ queryKey: qk.versions(sectionId) });
    },
  });
}

// ------------------------------------------------------------------ comments
export function useComments(projectId: string, sectionId?: string, enabled = true) {
  return useQuery({
    queryKey: qk.projects.comments(projectId, sectionId),
    queryFn: () => projectsApi.comments(projectId, sectionId),
    enabled,
  });
}

export function useCommentMutations(projectId: string) {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: ["projects", projectId, "comments"] });
  return {
    add: useMutation({ mutationFn: (b: CommentIn) => projectsApi.addComment(projectId, b), onSuccess: invalidate }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: CommentUpdate }) => projectsApi.updateComment(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: (id: string) => projectsApi.deleteComment(id), onSuccess: invalidate }),
  };
}
