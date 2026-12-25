import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";

export function MarkdownPreview({ content }: { content: string }) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml urlTransform={(url, key) => {
    if (key === "src") return /^data:image\/png;base64,[a-zA-Z0-9+/]+=*$/.test(url) ? url : undefined;
    return defaultUrlTransform(url);
  }}>{content}</ReactMarkdown>;
}
