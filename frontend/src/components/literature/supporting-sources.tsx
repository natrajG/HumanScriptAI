import type { LiteratureRow } from "@/lib/types";
import { ExternalLinks } from "./external-links";

export function SupportingSources({ ids, rows }: { ids?: string[]; rows: LiteratureRow[] }) {
  return ids?.map((id) => {
    const row = rows.find((r) => r.source_id === id);
    if (!row) return <p key={id} className="text-warning">Source excluded or unavailable</p>;
    return (
      <details key={id} className="mt-1 text-xs">
        <summary className="cursor-pointer text-primary">{row.title} ({row.year ?? "n.d."})</summary>
        <div className="my-2 space-y-1 border-l pl-3">
          <p className="font-medium">Abstract or upload excerpt only — verify against the full text.</p>
          <p>{row.abstract || "No excerpt available."}</p>
          <ExternalLinks doi={row.doi} url={row.url} pdfUrl={row.pdf_url} />
        </div>
      </details>
    );
  });
}
