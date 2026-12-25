import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";

export interface DiagramStep {
  label: string;
  shape: "box" | "rounded" | "oval";
  arrow: "forward" | "reverse" | "both" | "none";
}

export interface Diagram {
  steps: DiagramStep[];
  layout: "horizontal" | "vertical";
  ratio: "16:9" | "4:3" | "1:1";
  theme: "blue" | "green" | "mono";
}

export interface AssetInput {
  kind: "figure" | "table";
  caption: string;
  alt: string;
  origin: string;
  attribution: string;
  permission: string;
  disclosure: string;
  approved: boolean;
  rows: string[][];
  diagram?: Diagram | null;
  previous_id?: string;
}

export interface AssetVersion extends AssetInput {
  id: string;
  asset_id: string;
  version: number;
  label: string | null;
  section_id: string | null;
}

export function useAssets(project: string, enabled = true) {
  return useQuery({
    queryKey: qk.projects.assets(project),
    queryFn: () => api.get<AssetVersion[]>(`/projects/${project}/assets`),
    enabled: !!project && enabled,
  });
}

export function createAsset(project: string, metadata: AssetInput, file?: File) {
  const data = new FormData();
  data.append("metadata", JSON.stringify(metadata));
  if (file) data.append("file", file);
  return api.post<AssetVersion>(`/projects/${project}/assets`, data);
}

export function useFigureImage(project: string, id: string) {
  return useQuery({
    queryKey: ["projects", project, "figure", id],
    queryFn: async () => (await api.blob(`/projects/${project}/assets/${id}/image`)).blob,
    staleTime: Infinity,
    retry: false,
  });
}
