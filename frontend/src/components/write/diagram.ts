import type { Diagram, DiagramStep } from "@/lib/api/assets";

export function parseSteps(text: string): DiagramStep[] {
  const labels = text.trim().split(/\r?\n|->|→/).map(s => s.trim());
  if (labels.length < 2 || labels.length > 6 || labels.some(s => !s || s.length > 36)) {
    throw new Error("Enter 2–6 steps, each with 1–36 characters, separated by -> or new lines.");
  }
  return labels.map((label, i) => ({ label, shape: "rounded", arrow: i === labels.length - 1 ? "none" : "forward" }));
}

function labelLines(label: string, limit: number) {
  const chars = Array.from(label.trim());
  const lines: string[] = [];
  while (chars.length > limit) {
    const space = chars.lastIndexOf(" ", limit);
    lines.push(chars.splice(0, space >= limit / 2 ? space + 1 : limit).join("").trim());
  }
  if (chars.length) lines.push(chars.join(""));
  return lines;
}

export function diagramSvg({ steps, layout, ratio, theme }: Diagram) {
  const w = 1600, h = ratio === "16:9" ? 900 : ratio === "4:3" ? 1200 : 1600;
  const vertical = layout === "vertical";
  const pitch = ((vertical ? h : w) - 48) / steps.length;
  const width = vertical ? 960 : pitch - 76;
  const height = vertical ? Math.min(220, pitch - 56) : 360;
  const [ink, fill] = theme === "blue" ? ["#164578", "#eaf4ff"] :
    theme === "green" ? ["#115744", "#e4f7ec"] : ["#171717", "#ffffff"];
  const parts = [`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">`,
    `<rect width="100%" height="100%" fill="white"/>`];
  steps.forEach(({ label, shape, arrow }, i) => {
    const pos = 24 + pitch * (i + 0.5);
    const x = vertical ? w / 2 : pos, y = vertical ? pos : h / 2;
    parts.push(`<g transform="translate(${x} ${y})" stroke="${ink}" stroke-width="4" fill="${fill}">`,
      shape === "oval" ? `<ellipse rx="${width / 2}" ry="${height / 2}"/>` :
        `<rect x="${-width / 2}" y="${-height / 2}" width="${width}" height="${height}" rx="${shape === "box" ? 0 : 24}"/>`);
    const usable = width * (shape === "oval" ? 0.73 : 0.86);
    const font = Math.min(38, Math.floor(height / 3), Math.max(22, Math.floor(usable / 7)));
    const lines = labelLines(label, Math.floor(usable / (font * 0.65)));
    lines.forEach((line, j) => {
      const text = line.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
      const length = Math.min(usable, Array.from(line).length * font * 0.58);
      const baseline = (j - (lines.length - 1) / 2) * font * 1.2 + font * 0.34;
      parts.push(`<text y="${baseline}" text-anchor="middle" font-family="sans-serif" font-size="${font}" ` +
        `textLength="${length}" lengthAdjust="spacingAndGlyphs" stroke="none" fill="${ink}">${text}</text>`);
    });
    if (arrow !== "none" && i < steps.length - 1) {
      const start = (vertical ? height : width) / 2 + 6, end = pitch - start;
      parts.push(`<g transform="rotate(${vertical ? 90 : 0})" fill="${ink}">`,
        `<path d="M${start} 0 H${end}"/>`);
      if (arrow !== "forward") parts.push(`<path d="M${start} 0 l14 -8 v16 Z"/>`);
      if (arrow !== "reverse") parts.push(`<path d="M${end} 0 l-14 -8 v16 Z"/>`);
      parts.push("</g>");
    }
    parts.push("</g>");
  });
  return parts.join("") + "</svg>";
}

export function diagramUrl(diagram: Diagram) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(diagramSvg(diagram))}`;
}

export async function diagramPng(diagram: Diagram): Promise<File> {
  const image = new Image();
  image.src = diagramUrl(diagram);
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Your browser cannot render this diagram.");
  context.drawImage(image, 0, 0);
  return new Promise((resolve, reject) => canvas.toBlob(blob => {
    if (!blob) reject(new Error("Could not create the diagram PNG."));
    else resolve(new File([blob], "diagram.png", { type: "image/png" }));
  }, "image/png"));
}
