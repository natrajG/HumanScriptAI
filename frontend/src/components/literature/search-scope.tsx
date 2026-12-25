"use client";
import { useState } from "react";
import { SEARCH_PROVIDERS } from "@/lib/providers-list";
import type { SearchProvider } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";

export function useSearchScope() {
  const [library, setLibrary] = useState(false);
  const [providers, setProviders] = useState<SearchProvider[]>(["openalex", "crossref", "arxiv"]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const error = [from, to].some((v) => v && !/^[1-9]\d{3}$/.test(v)) ? "Enter four-digit years."
    : from && to && from > to ? "Start year must not exceed end year."
    : !library && !providers.length ? "Choose a provider or use the library only." : null;
  return {
    library, setLibrary, providers, setProviders, from, setFrom, to, setTo, error,
    params: { library_only: library, providers: library ? [] : providers,
      year_from: from ? Number(from) : null, year_to: to ? Number(to) : null },
  };
}

export function SearchScope({ scope }: { scope: ReturnType<typeof useSearchScope> }) {
  const year = new Date().getFullYear();
  return (
    <div className="space-y-3 text-sm">
      <label className="flex items-center gap-2">
        <Checkbox checked={scope.library} onCheckedChange={(v) => scope.setLibrary(v === true)} />
        Included project sources only
      </label>
      {scope.library ? (
        <p className="text-xs text-muted-foreground">Matches phrases in titles, abstracts or DOIs. No scholarly indexes are queried.</p>
      ) : (
        <fieldset className="flex flex-wrap gap-x-4 gap-y-2">
          <legend className="sr-only">Providers</legend>
          {SEARCH_PROVIDERS.map((p) => (
            <label key={p.value} className="flex items-center gap-1.5">
              <Checkbox checked={scope.providers.includes(p.value)}
                onCheckedChange={(checked) => scope.setProviders((prev) =>
                  checked ? [...prev, p.value] : prev.filter((x) => x !== p.value))} />
              {p.label}
            </label>
          ))}
        </fieldset>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <label>From year<Input className="w-24" inputMode="numeric" placeholder="Any" maxLength={4}
          value={scope.from} onChange={(e) => scope.setFrom(e.target.value)} /></label>
        <label>To year<Input className="w-24" inputMode="numeric" placeholder="Any" maxLength={4}
          value={scope.to} onChange={(e) => scope.setTo(e.target.value)} /></label>
        <Button type="button" size="sm" variant="outline" onClick={() => {
          scope.setFrom(String(year - 9)); scope.setTo(String(year));
        }}>Last 10 years ({year - 9}–{year})</Button>
      </div>
      <p className="text-xs text-muted-foreground">Both years are inclusive. Date filters exclude undated sources.</p>
      {scope.error && <p role="alert" className="text-destructive">{scope.error}</p>}
    </div>
  );
}
