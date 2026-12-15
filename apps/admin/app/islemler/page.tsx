// Panelde kimin ne zaman neyi değiştirdiği.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { AuditList } from "@/components/audit-list";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadAuditLogs } from "@/lib/audit-logs";
import { loadModels } from "@/lib/models";

const TITLE = "İşlem geçmişi";
const HREF = "/islemler";

export default async function Page({ searchParams }: PageProps<"/islemler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { imlec } = await searchParams;
  const cursor = typeof imlec === "string" ? imlec : undefined;
  const [loaded, loadedModels] = await Promise.all([
    loadAuditLogs(admin.client, cursor),
    loadModels(admin.client),
  ]);
  if (loaded.status === "bad-cursor") redirect(HREF);
  if (loaded.status !== "ready") {
    return <LoadFailed current={HREF} status={loaded.status} title={TITLE} retryHref={HREF} />;
  }
  // Model adları okunamazsa kayıtlar yine görünür, adın yerinde kimlik yazar.
  const models = loadedModels.status === "ready" ? loadedModels.models : [];
  const names = new Map(models.map((model) => [model.id, model.display_name]));
  return (
    <Panel
      current={HREF}
      title={TITLE}
      description="Model, fiyat ve kural değişiklikleri. Bu kayıtlar değiştirilemez ve silinemez."
    >
      <AuditList logs={loaded.logs} userId={admin.userId} nameOf={(id) => names.get(id) ?? id} />
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={HREF}>En yeni işlemler</Link>
          </Button>
        )}
        {loaded.nextCursor && (
          <Button asChild variant="outline">
            <Link href={`${HREF}?imlec=${encodeURIComponent(loaded.nextCursor)}`}>
              Daha eski işlemler
            </Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}
