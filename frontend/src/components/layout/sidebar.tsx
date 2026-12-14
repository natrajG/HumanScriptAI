"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { PanelLeftClose, PanelLeftOpen, ShieldCheck } from "lucide-react";
import { Logo } from "@/components/common/logo";
import { Button } from "@/components/ui/button";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { useWorkspaceStore } from "@/stores/workspace";
import { useAuthStore } from "@/stores/auth";
import { cn } from "@/lib/utils";
import { NAV_ITEMS, isNavActive, resolveNavHref } from "./nav-items";

export function SidebarNav({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname() ?? "";
  const projectId = useWorkspaceStore((s) => s.currentProjectId);
  const isAdmin = useAuthStore((s) => s.user?.role === "admin");
  const adminActive = pathname === "/admin" || pathname.startsWith("/admin/");
  const items = isAdmin ? NAV_ITEMS.filter((item) => item.href === "/settings") : NAV_ITEMS;
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {isAdmin && (
        <Link
          href="/admin"
          onClick={onNavigate}
          aria-current={adminActive ? "page" : undefined}
          className={cn(
            "group mb-1 flex items-center gap-3 rounded-md border border-primary/25 bg-primary/5 px-2.5 py-2 text-sm font-medium text-primary transition-colors hover:bg-primary/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            adminActive && "bg-primary/15",
            collapsed && "justify-center px-0",
          )}
        >
          <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden />
          {collapsed ? <span className="sr-only">Admin Console</span> : <span className="flex-1 truncate">Admin Console</span>}
        </Link>
      )}
      {items.map((item, i) => {
        const active = isNavActive(item, pathname);
        const Icon = item.icon;
        const link = (
          <Link
            key={item.label}
            href={resolveNavHref(item, projectId)}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "group flex items-center gap-3 rounded-md px-2.5 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              active && "bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary",
              collapsed && "justify-center px-0",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden />
            {collapsed ? <span className="sr-only">{item.label}</span> : (
              <span className="flex-1 truncate">
                {!isAdmin && <span className="mr-1.5 text-xs tabular-nums text-muted-foreground/70">{i + 1}</span>}
                {item.label}
              </span>
            )}
          </Link>
        );
        return collapsed ? <SimpleTooltip key={item.label} content={item.label}>{link}</SimpleTooltip> : link;
      })}
    </nav>
  );
}

export function Sidebar() {
  const collapsed = useWorkspaceStore((s) => s.sidebarCollapsed);
  const toggle = useWorkspaceStore((s) => s.toggleSidebar);
  const isAdmin = useAuthStore((s) => s.user?.role === "admin");
  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-screen shrink-0 flex-col border-r bg-card/50 transition-[width] md:flex",
        collapsed ? "w-16" : "w-64",
      )}
    >
      <div className={cn("flex h-14 items-center border-b px-4", collapsed && "justify-center px-0")}>
        <Link href={isAdmin ? "/admin" : "/dashboard"} aria-label="HumanScriptAI home"><Logo compact={collapsed} /></Link>
      </div>
      <div className="flex-1 overflow-y-auto p-2">
        <SidebarNav collapsed={collapsed} />
      </div>
      <div className={cn("border-t p-2", collapsed && "flex justify-center")}>
        <Button variant="ghost" size="sm" onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="w-full justify-start">
          {collapsed ? <PanelLeftOpen /> : <><PanelLeftClose /> Collapse</>}
        </Button>
      </div>
    </aside>
  );
}
