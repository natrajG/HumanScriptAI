import type { SearchProvider } from "@/lib/types";

export const SEARCH_PROVIDERS: { value: SearchProvider; label: string }[] = [
  { value: "openalex", label: "OpenAlex" },
  { value: "crossref", label: "Crossref" },
  { value: "semantic_scholar", label: "Semantic Scholar" },
  { value: "arxiv", label: "arXiv" },
  { value: "pubmed", label: "PubMed" },
];
