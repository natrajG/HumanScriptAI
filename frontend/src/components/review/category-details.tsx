"use client";
import { CheckCircle2, CircleSlash, XCircle } from "lucide-react";
import { humanize } from "@/lib/utils";

type Json = unknown;

interface ChecklistItem { id?: string; criterion?: string; status?: string; evidence?: string | null; suggestion?: string | null }

function StatusIcon({ status }: { status?: string | boolean }) {
  if (status === "met" || status === true) return <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-label="Met" />;
  if (status === "not_applicable") return <CircleSlash className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-label="Not applicable" />;
  return <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-label="Not met" />;
}

function fmt(v: Json): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") return v <= 1 && v > 0 && !Number.isInteger(v) ? `${Math.round(v * 100)}%` : String(Math.round(v * 100) / 100);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

function Checklist({ items }: { items: ChecklistItem[] }) {
  return (
    <ul className="space-y-2">
      {items.map((it, i) => (
        <li key={it.id ?? i} className="flex gap-2 text-sm">
          <StatusIcon status={it.status} />
          <div className="min-w-0">
            <p>{it.id && <span className="mr-1 font-mono text-xs text-muted-foreground">{it.id}</span>}{it.criterion}</p>
            {it.evidence && <p className="text-xs italic text-muted-foreground">{it.evidence}</p>}
            {it.status === "not_met" && it.suggestion && <p className="text-xs"><span className="font-medium">Fix:</span> {it.suggestion}</p>}
          </div>
        </li>
      ))}
    </ul>
  );
}

function ObjectRows({ rows }: { rows: Record<string, Json>[] }) {
  const cols = Array.from(new Set(rows.flatMap((r) => Object.keys(r)))).filter((c) => typeof rows[0]?.[c] !== "object" || rows[0]?.[c] === null);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead><tr>{cols.map((c) => <th key={c} className="px-2 py-1 text-left font-medium text-muted-foreground">{humanize(c)}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t">{cols.map((c) => <td key={c} className="px-2 py-1">{fmt(r[c])}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Renders the explicit criteria/evidence behind a review score (checklists, boolean checks, metrics). */
export function CategoryDetails({ details }: { details: Json }) {
  if (!details || typeof details !== "object") return <p className="text-sm text-muted-foreground">No details recorded.</p>;
  const d = details as Record<string, Json>;
  const scalars = Object.entries(d).filter(([k, v]) => k !== "criteria" && (v === null || typeof v !== "object"));
  return (
    <div className="space-y-3">
      {typeof d.criteria === "string" && <p className="text-sm text-muted-foreground">{d.criteria}</p>}
      {Object.entries(d).map(([k, v]) => {
        if (Array.isArray(v) && v.length && typeof v[0] === "object") {
          const isChecklist = "criterion" in (v[0] as object) || "status" in (v[0] as object);
          return (
            <div key={k}>
              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{humanize(k)}</h4>
              {isChecklist ? <Checklist items={v as ChecklistItem[]} /> : <ObjectRows rows={v as Record<string, Json>[]} />}
            </div>
          );
        }
        if (v && typeof v === "object" && !Array.isArray(v)) {
          const entries = Object.entries(v as Record<string, Json>);
          const allBool = entries.every(([, x]) => typeof x === "boolean");
          return (
            <div key={k}>
              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{humanize(k)}</h4>
              {allBool ? (
                <ul className="space-y-1">
                  {entries.map(([ck, cv]) => (
                    <li key={ck} className="flex gap-2 text-sm"><StatusIcon status={cv as boolean} />{humanize(ck)}</li>
                  ))}
                </ul>
              ) : (
                <dl className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-xs">
                  {entries.map(([ck, cv]) => (
                    <div key={ck} className="contents"><dt className="text-muted-foreground">{humanize(ck)}</dt><dd>{fmt(cv)}</dd></div>
                  ))}
                </dl>
              )}
            </div>
          );
        }
        return null;
      })}
      {scalars.length > 0 && (
        <dl className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-xs">
          {scalars.map(([k, v]) => (
            <div key={k} className="contents"><dt className="text-muted-foreground">{humanize(k)}</dt><dd>{fmt(v)}</dd></div>
          ))}
        </dl>
      )}
    </div>
  );
}
