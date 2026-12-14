import { Fragment } from "react";

const RE = /(\[(?:AUTHOR INPUT NEEDED|CITATION NEEDED)[^\]]*\])/g;

/** Renders plain text with [AUTHOR INPUT NEEDED…] / [CITATION NEEDED…] placeholders highlighted. */
export function PlaceholderText({ text }: { text: string }) {
  const parts = text.split(RE);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 1 ? <mark key={i} className="placeholder-mark">{p}</mark> : <Fragment key={i}>{p}</Fragment>,
      )}
    </>
  );
}
