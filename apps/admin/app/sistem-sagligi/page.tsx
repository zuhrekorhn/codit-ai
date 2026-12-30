// Sistem sağlığı: servislerin, altyapının ve olay kuyruklarının şu anki durumu.
import { Entrance } from "@/app/entrance";
import { AutoRefresh } from "@/components/auto-refresh";
import { HealthSummary } from "@/components/health-summary";
import { HealthTables } from "@/components/health-tables";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadSystemHealth } from "@/lib/system-health";

const TITLE = "Sistem sağlığı";
const HREF = "/sistem-sagligi";
const REFRESH_MS = 15_000;

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const loaded = await loadSystemHealth(admin.client);
  if (loaded.status !== "ready") {
    return (
      <>
        <LoadFailed
          current={HREF}
          service="Kullanım"
          status={loaded.status}
          title={TITLE}
          retryHref={HREF}
        />
        {loaded.status === "unavailable" && <AutoRefresh everyMs={REFRESH_MS} />}
      </>
    );
  }
  return (
    <Panel
      current={HREF}
      title={TITLE}
      description="Şu anki durum. Sayfa açıkken 15 saniyede bir yenilenir."
    >
      <AutoRefresh everyMs={REFRESH_MS} />
      <HealthSummary health={loaded.health} />
      <HealthTables health={loaded.health} />
    </Panel>
  );
}
