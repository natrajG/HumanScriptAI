export const MAX_WORDS = 10_000;
const tokens = (text: string) => text.toLowerCase().match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu) ?? [];
export const wordTotal = (text: string) => tokens(text).length;

export const patterns = {
  opening: "Repeated opening",
  ending: "Repeated ending",
  phrase: "Repeated phrase",
  stock: "Stock expression",
  rhythm: "Uniform sentence length",
  dense: "Long, layered sentence",
};
type Pattern = keyof typeof patterns;
type Sentence = { start: number; text: string; reasons: Map<Pattern, string> };
const stock = /\b(it is (?:important|worth|crucial) to (?:note|mention|remember)|in today['’]s (?:fast-paced|rapidly evolving) world|in conclusion|in essence|plays? a (?:crucial|pivotal|vital) role|a significant aspect|merits consideration|it inquires (?:if|whether))\b/i;

export function analyzeWriting(text: string) {
  const sentences: Sentence[] = [];
  const groups = new Map<string, number[]>();
  const lengths: number[] = [];
  const splitter = new Intl.Segmenter("en", { granularity: "sentence" });
  for (const { segment, index } of splitter.segment(text)) {
    const words = tokens(segment);
    if (!words.length) continue;
    const i = sentences.length;
    const reasons = new Map<Pattern, string>();
    sentences.push({ text: segment.trim(), start: index + segment.length - segment.trimStart().length, reasons });
    lengths.push(words.length);
    const match = segment.match(stock);
    if (match) reasons.set("stock", `“${match[0]}” is a common formula. Could you say it more directly?`);
    if (words.length >= 30 && (segment.match(/[,;:]/g)?.length ?? 0) >= 3) {
      reasons.set("dense", `${words.length} words with several clauses or list items. Check whether two sentences would be clearer.`);
    }
    if (words.length >= 4) {
      const keys = new Set([`opening:${words.slice(0, 2).join(" ")}`, `ending:${words.slice(-2).join(" ")}`]);
      for (let j = 0; j <= words.length - 4; j++) keys.add(`phrase:${words.slice(j, j + 4).join(" ")}`);
      for (const key of keys) {
        const ids = groups.get(key);
        if (ids) ids.push(i);
        else groups.set(key, [i]);
      }
    }
    if (i >= 3) {
      const recent = lengths.slice(-4);
      const min = Math.min(...recent);
      if (min >= 6 && Math.max(...recent) - min <= 2) {
        for (const s of sentences.slice(-4)) {
          s.reasons.set("rhythm", "Four consecutive sentences differ by at most two words in length.");
        }
      }
    }
  }
  for (const [key, ids] of groups) {
    const kind = key.startsWith("opening:") ? "opening" : key.startsWith("ending:") ? "ending" : "phrase";
    if (ids.length < (kind === "phrase" ? 2 : 3)) continue;
    for (const i of ids) {
      const reasons = sentences[i].reasons;
      if (!reasons.has(kind)) reasons.set(kind, `“${key.split(":")[1]}” occurs in ${ids.length} sentences.`);
    }
  }
  const counts = new Map<Pattern, number>();
  const flagged = sentences.filter(s => s.reasons.size > 0);
  for (const s of flagged) {
    for (const key of s.reasons.keys()) counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const percent = sentences.length ? Math.round(100 * flagged.length / sentences.length) : 0;
  return { sentences, counts, flagged: flagged.length, percent };
}

export type WritingReport = ReturnType<typeof analyzeWriting>;

export function reportText(report: WritingReport) {
  return [
    `Writing patterns: ${report.flagged} of ${report.sentences.length} sentences flagged (${report.percent}%).`,
    "This is not an AI-authorship probability.",
    ...report.sentences.flatMap((s, i) => s.reasons.size ? [
      `\nSentence ${i + 1}: ${s.text}`,
      ...Array.from(s.reasons, ([key, reason]) => `${patterns[key]}: ${reason}`),
    ] : []),
  ].join("\n");
}
