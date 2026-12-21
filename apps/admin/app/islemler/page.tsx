// Panelde kimin ne zaman neyi değiştirdiği. Kayıtlar iki serviste durur, her sekme birini gösterir.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { AuditList } from "@/components/audit-list";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { Tabs } from "@/components/tabs";
import { loadAdmin } from "@/lib/admin";
import { type AuditSource, loadAuditLogs, loadOwners, type Targets } from "@/lib/audit-logs";
import type { gatewayClient } from "@/lib/bff";
import { loadModels } from "@/lib/models";

const TITLE = "İşlem geçmişi";
const HREF = "/islemler";
const CREDITS = "krediler";
const CREDITS_HREF = `${HREF}?sekme=${CREDITS}`;

export default async function Page({ searchParams }: PageProps<"/islemler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { imlec, sekme } = await searchParams;
  const cursor = typeof imlec === "string" ? imlec : undefined;
  const source: AuditSource = sekme === CREDITS ? "billing" : "model";
  const href = source === "billing" ? CREDITS_HREF : HREF;
  const loading = loadAuditLogs(admin.client, source, cursor);
  // Üyelerin adı kayıtlara bakılarak, modellerin adı kayıtlarla aynı anda okunur.
  const modelsLoading = source === "model" ? loadModelTargets(admin.client) : null;
  const loaded = await loading;
  if (loaded.status === "bad-cursor") redirect(href);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service={source === "billing" ? "Kredi" : "Model"}
        status={loaded.status}
        title={TITLE}
        retryHref={href}
      />
    );
  }
  const targets = await (modelsLoading ?? loadOwners(admin.client, loaded.logs));
  return (
    <Panel
      current={HREF}
      title={TITLE}
      description="Panelden yapılan değişiklikler. Bu kayıtlar değiştirilemez ve silinemez."
    >
      <Tabs
        name="Kayıt türü"
        current={href}
        items={[
          { href: HREF, name: "Modeller, kurallar ve promptlar" },
          { href: CREDITS_HREF, name: "Krediler ve sınırlar" },
        ]}
      />
      <AuditList logs={loaded.logs} userId={admin.userId} targets={targets} />
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={href}>En yeni işlemler</Link>
          </Button>
        )}
        {loaded.nextCursor && (
          <Button asChild variant="outline">
            <Link
              href={`${href}${href.includes("?") ? "&" : "?"}imlec=${encodeURIComponent(loaded.nextCursor)}`}
            >
              Daha eski işlemler
            </Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}

// Model adları okunamazsa kayıtlar yine görünür.
async function loadModelTargets(client: ReturnType<typeof gatewayClient>): Promise<Targets> {
  const loaded = await loadModels(client);
  const models = loaded.status === "ready" ? loaded.models : [];
  return new Map(models.map(({ id, display_name: name }) => [id, { name }]));
}
