"use client";
import { useEffect, useState } from "react";
import { Node } from "@tiptap/core";
import { NodeViewWrapper, ReactNodeViewRenderer, type NodeViewProps } from "@tiptap/react";
import { type AssetVersion, useAssets, useFigureImage } from "@/lib/api/assets";

function FigureImage({ project, item }: { project: string; item: AssetVersion }) {
  const image = useFigureImage(project, item.id);
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!image.data) return;
    const url = URL.createObjectURL(image.data);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [image.data]);
  if (image.error) return <p role="alert">Figure unavailable. {image.error.message}</p>;
  // The authenticated endpoint returns a private blob, not a public image URL.
  // eslint-disable-next-line @next/next/no-img-element
  return src ? <img className="mx-auto max-h-96 max-w-full" src={src} alt={item.alt} /> : <p>Loading figure…</p>;
}

export function AssetDisplay({ project, item }: { project: string; item: AssetVersion }) {
  return <figure className="overflow-auto">
    {item.kind === "figure" ? <FigureImage key={item.id} project={project} item={item} />
      : <table className="w-full text-left text-sm" aria-label={item.alt}>
        <thead><tr>{item.rows[0].map((cell, j) => <th key={j} className="border p-2">{cell}</th>)}</tr></thead>
        <tbody>{item.rows.slice(1).map((row, i) => <tr key={i}>
          {row.map((cell, j) => <td key={j} className="border p-2">{cell}</td>)}
        </tr>)}</tbody>
      </table>}
    <figcaption className="mt-2 text-sm">{item.label ?? item.kind} · v{item.version}: {item.caption}
      {" "}{item.attribution} {item.disclosure}{!item.approved && " · Awaiting approval"}</figcaption>
  </figure>;
}

function AssetView({ node, extension, selected }: NodeViewProps) {
  const project: string = extension.options.project;
  const query = useAssets(project);
  const inline = node.type.name === "assetRef";
  const item = query.data?.find(a => inline ? a.asset_id === node.attrs.id && a.section_id : a.id === node.attrs.id);
  return <NodeViewWrapper as={inline ? "span" : "div"} contentEditable={false}
    className={`${inline ? "text-primary" : "my-3 rounded-md border p-3"} ${selected ? "ring-2 ring-primary" : ""}`}>
    {query.isLoading ? "Loading…" : query.error ? "Could not load manuscript assets" : inline
      ? item?.label ?? "[Unplaced figure or table]" : item
        ? <AssetDisplay project={project} item={item} /> : "[Missing figure or table]"}
  </NodeViewWrapper>;
}

export function assetNode(project: string, inline: boolean) {
  const attr = inline ? "data-xref" : "data-asset";
  const tag = inline ? "span" : "figure";
  return Node.create({
    name: inline ? "assetRef" : "assetBlock",
    group: inline ? "inline" : "block",
    inline,
    atom: true,
    addOptions: () => ({ project }),
    addAttributes: () => ({
      id: { default: null, parseHTML: el => el.getAttribute(attr), renderHTML: attrs => ({ [attr]: attrs.id }) },
    }),
    parseHTML: () => [{ tag: `${tag}[${attr}]`, priority: 110 }],
    renderHTML: ({ HTMLAttributes }) => [tag, HTMLAttributes],
    renderText: () => inline ? "[Cross-reference]" : "[Figure or table]",
    addNodeView: project ? () => ReactNodeViewRenderer(AssetView) : undefined,
  });
}
