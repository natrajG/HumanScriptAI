"use client";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { researchApi } from "@/lib/api/research";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";

export function EvidencePdf({ projectId, documentId, page }: {
  projectId: string; documentId: string; page?: number | null;
}) {
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const pdf = useQuery({
    queryKey: ["projects", projectId, "pdf", documentId],
    queryFn: () => researchApi.evidencePdf(projectId, documentId),
    enabled: open, gcTime: 0, retry: false,
  });
  useEffect(() => {
    if (!open || !pdf.data) return;
    const objectUrl = URL.createObjectURL(pdf.data.blob);
    setUrl(objectUrl);
    return () => { URL.revokeObjectURL(objectUrl); setUrl(""); };
  }, [open, pdf.data]);
  const location = page ? `#page=${page}` : "";
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm">Read PDF{page ? ` · p. ${page}` : ""}</Button></DialogTrigger>
      <DialogContent className="max-w-5xl">
        <DialogHeader><DialogTitle>Uploaded evidence</DialogTitle></DialogHeader>
        {pdf.error ? <p role="alert">{pdf.error.message}</p> : url ? <>
          <a href={url + location} target="_blank" rel="noopener noreferrer" className="text-sm underline">Open in a new tab</a>
          <iframe title="Evidence PDF" className="h-[70vh] w-full" src={url + location} />
        </> : <p>Loading PDF…</p>}
      </DialogContent>
    </Dialog>
  );
}
