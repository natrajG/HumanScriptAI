import { ExternalLink } from "lucide-react";
import { doiUrl } from "@/lib/utils";

/** DOI / URL / PDF links so authors can verify metadata at the source. */
export function ExternalLinks({ doi, url, pdfUrl }: { doi?: string | null; url?: string | null; pdfUrl?: string | null }) {
  const d = doiUrl(doi);
  if (!d && !url && !pdfUrl) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      {d && (
        <a href={d} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
          DOI {doi} <ExternalLink className="h-3 w-3" aria-hidden />
        </a>
      )}
      {url && url !== d && (
        <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
          Verify at source <ExternalLink className="h-3 w-3" aria-hidden />
        </a>
      )}
      {pdfUrl && (
        <a href={pdfUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
          PDF <ExternalLink className="h-3 w-3" aria-hidden />
        </a>
      )}
    </span>
  );
}

export function authorLine(authors: string[], max = 3): string {
  if (!authors.length) return "Unknown authors";
  return authors.length > max ? `${authors.slice(0, max).join(", ")} et al.` : authors.join(", ");
}
