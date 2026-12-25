import StarterKit from "@tiptap/starter-kit";
import Placeholder from "@tiptap/extension-placeholder";
import Link from "@tiptap/extension-link";
import Underline from "@tiptap/extension-underline";
import TextAlign from "@tiptap/extension-text-align";
import CharacterCount from "@tiptap/extension-character-count";
import { Citation } from "./citation-node";
import { assetNode } from "./asset-node";
import { PlaceholderHighlight } from "./placeholder-highlight";

/** Editor schema kept in line with the backend HTML sanitizer whitelist. */
export function manuscriptExtensions(placeholder = "Start writing, or ask the assistant to draft this section…", project = "") {
  return [
    StarterKit.configure({ heading: { levels: [2, 3, 4] } }),
    Underline,
    Link.configure({ openOnClick: false, autolink: true, protocols: ["http", "https", "mailto"], HTMLAttributes: { rel: "noopener noreferrer", target: null } }),
    TextAlign.configure({ types: ["paragraph"] }),
    CharacterCount,
    Placeholder.configure({ placeholder }),
    Citation,
    assetNode(project, false),
    assetNode(project, true),
    PlaceholderHighlight,
  ];
}
