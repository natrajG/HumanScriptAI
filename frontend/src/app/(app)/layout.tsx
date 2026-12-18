import { AuthGuard } from "@/components/auth/auth-guard";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { SubscriptionBanner } from "@/components/layout/subscription-banner";
import { UpgradeModal } from "@/components/layout/upgrade-modal";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <div className="flex min-h-screen">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar />
          <SubscriptionBanner />
          <main id="main" className="flex-1">{children}</main>
        </div>
      </div>
      <UpgradeModal />
    </AuthGuard>
  );
}
