import {
  BookOpen, ClipboardCheck, FileText, FileOutput, FilePlus2, FolderKanban, LayoutDashboard, Library, PenLine, Settings,
  ScanText, type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  icon: LucideIcon;
  /** Absolute href, or a project sub-path (e.g. "write") when `projectScoped`. */
  href: string;
  projectScoped?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", icon: LayoutDashboard, href: "/dashboard" },
  { label: "Rewrite My Paper", icon: FileText, href: "/rewrite" },
  { label: "AI Writing Detector", icon: ScanText, href: "/ai-detector" },
  { label: "Assess Document", icon: ClipboardCheck, href: "/assessments" },
  { label: "My Research Projects", icon: FolderKanban, href: "/projects" },
  { label: "New paper or thesis", icon: FilePlus2, href: "/projects/new" },
  { label: "Literature Library", icon: Library, href: "literature", projectScoped: true },
  { label: "Reference Manager", icon: BookOpen, href: "references", projectScoped: true },
  { label: "Writing Workspace", icon: PenLine, href: "write", projectScoped: true },
  { label: "Quality Review", icon: ClipboardCheck, href: "review", projectScoped: true },
  { label: "Export Center", icon: FileOutput, href: "export", projectScoped: true },
  { label: "Settings", icon: Settings, href: "/settings" },
];

export function resolveNavHref(item: NavItem, projectId: string | null): string {
  if (!item.projectScoped) return item.href;
  return projectId ? `/projects/${projectId}/${item.href}` : `/go/${item.href}`;
}

export function isNavActive(item: NavItem, pathname: string): boolean {
  if (item.projectScoped) {
    return new RegExp(`^/(projects/[^/]+|go)/${item.href}(/|$)`).test(pathname);
  }
  if (item.href === "/projects") {
    return pathname === "/projects" || (/^\/projects\/[^/]+\/?$/.test(pathname) && pathname !== "/projects/new");
  }
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}
