// Panelde kimin ne zaman neyi değiştirdiği. Kayıtlar iki serviste durur, her sekme birini gösterir.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { AuditList } from "@/components/audit-list";
import { ListFilter } from "@/components/list-filter";
import { LoadFailed } from "@/components/load-failed";
import { NothingFound } from "@/components/nothing-found";
import { Panel } from "@/components/panel";
import { Tabs } from "@/components/tabs";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { loadAuditLogs, loadBillingTargets, type Targets } from "@/lib/audit-logs";
import type { gatewayClient } from "@/lib/bff";
import { loadCreditRate } from "@/lib/credit-rate";
import { istanbulDay, rangeParams, readOptionalRange } from "@/lib/date-range";
import { BILLING_TOPICS, chosenIn, MODEL_TOPICS } from "@/lib/list-filters";
import { loadModels } from "@/lib/models";

const TITLE = "İşlem geçmişi";
const DESCRIPTION = "Panelden yapılan değişiklikler. Bu kayıtlar değiştirilemez ve silinemez.";
const HREF = "/islemler";
const CREDITS = "krediler";
const CREDITS_HREF = `${HREF}?sekme=${CREDITS}`;

export default async function Page({ searchParams }: PageProps<"/islemler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const isBilling = query.sekme === CREDITS;
  const tab: Record<string, string> = isBilling ? { sekme: CREDITS } : {};
  const tabHref = isBilling ? CREDITS_HREF : HREF;
  const topics = isBilling ? BILLING_TOPICS : MODEL_TOPICS;
  const topic = chosenIn<{ key: string }>(topics, query.konu);
  const chosen = readOptionalRange(query, today);
  const top = (
    <>
      <Tabs
        name="Kayıt türü"
        current={tabHref}
        items={[
          { href: HREF, name: "Modeller, kurallar ve promptlar" },
          { href: CREDITS_HREF, name: "Krediler, paketler ve sınırlar" },
        ]}
      />
      <ListFilter
        href={HREF}
        query={query}
        today={today}
        chosen={chosen}
        kept={tab}
        choice={{
          name: "konu",
          label: "Konu",
          all: "Bütün konular",
          value: topic?.key,
          options: topics,
        }}
      />
    </>
  );
  if (chosen && "error" in chosen) {
    return (
      <Panel current={HREF} title={TITLE} description={DESCRIPTION}>
        {top}
      </Panel>
    );
  }

  const filters = {
    ...(chosen && rangeParams(chosen)),
    ...(topic && { konu: topic.key }),
  };
  const address = (extra: Record<string, string> = {}) =>
    addressOf(HREF, { ...tab, ...filters, ...extra });
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const range = chosen?.range;
  const loading = loadAuditLogs(
    admin.client,
    isBilling
      ? { source: "billing", range, topic: chosenIn(BILLING_TOPICS, query.konu)?.value }
      : { source: "model", range, topic: chosenIn(MODEL_TOPICS, query.konu)?.value },
    cursor,
  );
  // Üyelerin adı kayıtlara bakılarak, modellerin adı kayıtlarla aynı anda okunur.
  const modelsLoading = isBilling ? null : loadModelTargets(admin.client);
  const loaded = await loading;
  if (loaded.status === "bad-cursor") redirect(address());
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service={isBilling ? "Kredi" : "Model"}
        status={loaded.status}
        title={TITLE}
        retryHref={address()}
      />
    );
  }
  const [targets, rate] = await Promise.all([
    modelsLoading ?? loadBillingTargets(admin.client, loaded.logs),
    isBilling ? loadCreditRate(admin.client) : null,
  ]);
  const isFiltered = Object.keys(filters).length > 0;
  return (
    <Panel current={HREF} title={TITLE} description={DESCRIPTION}>
      {top}
      {isFiltered && loaded.logs.length === 0 ? (
        <NothingFound clearHref={tabHref} />
      ) : (
        <AuditList logs={loaded.logs} userId={admin.userId} targets={targets} rate={rate} />
      )}
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={address()}>En yeni işlemler</Link>
          </Button>
        )}
        {loaded.nextCursor && (
          <Button asChild variant="outline">
            <Link href={address({ imlec: loaded.nextCursor })}>Daha eski işlemler</Link>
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
