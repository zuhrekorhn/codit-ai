// Panelde kimin ne zaman neyi değiştirdiği. Kayıtlar dört serviste durur, her sekme birini gösterir.
import Link from "next/link";
import { redirect } from "next/navigation";

import type { AuditLog } from "@codit/api-client";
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
import { loadAdmins } from "@/lib/admins";
import { actorChoices, readActor } from "@/lib/audit-actors";
import {
  type AuditQuery,
  loadActorNames,
  loadAuditLogs,
  loadBillingTargets,
  loadUserTargets,
  type Targets,
} from "@/lib/audit-logs";
import type { gatewayClient } from "@/lib/bff";
import { loadCreditRate } from "@/lib/credit-rate";
import { type DateRange, istanbulDay, rangeParams, readOptionalRange } from "@/lib/date-range";
import {
  ACCOUNT_TOPICS,
  BILLING_TOPICS,
  CHAT_TOPICS,
  chosenIn,
  MODEL_TOPICS,
} from "@/lib/list-filters";
import { loadModels } from "@/lib/models";

const TITLE = "İşlem geçmişi";
const DESCRIPTION = "Panelden yapılan değişiklikler. Bu kayıtlar değiştirilemez ve silinemez.";
const HREF = "/islemler";

// Adreste sekme yoksa ya da tanınmıyorsa ilki açılır.
const TABS = [
  { key: null, source: "model", name: "Modeller, kurallar ve promptlar", topics: MODEL_TOPICS },
  {
    key: "krediler",
    source: "billing",
    name: "Krediler, paketler ve sınırlar",
    topics: BILLING_TOPICS,
  },
  {
    key: "kullanicilar",
    source: "account",
    name: "Kullanıcılar ve misafirler",
    topics: ACCOUNT_TOPICS,
  },
  { key: "sikayetler", source: "chat", name: "Şikâyetler ve mesajlar", topics: CHAT_TOPICS },
  // Bu serviste şimdilik tek konu var, konu kutusu yok.
  { key: "yuklemeler", source: "media-jobs", name: "Görsel yükleme", topics: [] },
] as const;
const SERVICES = {
  model: "Model",
  billing: "Kredi",
  account: "Hesap",
  chat: "Sohbet",
  "media-jobs": "Görsel",
};
// Seçilen yönetici bütün sekmelerde geçerlidir. Konular sekmeye özeldir, onlar taşınmaz.
const hrefOf = ({ key }: { key: string | null }, actor?: string) =>
  addressOf(HREF, { ...(key && { sekme: key }), ...(actor && { yonetici: actor }) });

export default async function Page({ searchParams }: PageProps<"/islemler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const current = TABS.find(({ key }) => key !== null && key === query.sekme) ?? TABS[0];
  const { source, topics } = current;
  const tab: Record<string, string> = current.key ? { sekme: current.key } : {};
  const tabHref = hrefOf(current);
  const actor = readActor(query.yonetici);
  const topic = chosenIn<{ key: string }>(topics, query.konu);
  const chosen = readOptionalRange(query, today);
  // Liste okunamazsa kutuda yalnızca sayfadaki kayıtları yapanlar olur.
  const adminsLoading = loadAdmins(admin.client);
  const topOf = (people: { key: string; name: string }[]) => (
    <>
      <Tabs
        name="Kayıt türü"
        current={hrefOf(current, actor)}
        items={TABS.map((item) => ({
          href: hrefOf(item, actor),
          name: item.name,
        }))}
      />
      <ListFilter
        href={HREF}
        query={query}
        today={today}
        chosen={chosen}
        kept={tab}
        choices={[
          ...(topics.length > 0
            ? [
                {
                  name: "konu",
                  label: "Konu",
                  all: "Bütün konular",
                  value: topic?.key,
                  options: topics,
                },
              ]
            : []),
          {
            name: "yonetici",
            label: "Yönetici",
            all: "Bütün yöneticiler",
            value: actor,
            options: people,
          },
        ]}
      />
    </>
  );
  const choicesFor = async (logs: AuditLog[], names: Map<string, string>) => {
    const listed = await adminsLoading;
    const admins = listed.status === "ready" ? listed.admins : [];
    return actorChoices({ admins, logs, names, selfId: admin.userId, chosen: actor });
  };
  if (chosen && "error" in chosen) {
    const people = await choicesFor([], new Map());
    return (
      <Panel current={HREF} title={TITLE} description={DESCRIPTION}>
        {topOf(people)}
      </Panel>
    );
  }

  const filters = {
    ...(chosen && rangeParams(chosen)),
    ...(topic && { konu: topic.key }),
    ...(actor && { yonetici: actor }),
  };
  const address = (extra: Record<string, string> = {}) =>
    addressOf(HREF, { ...tab, ...filters, ...extra });
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const wanted = { ...queryOf(source, query.konu, chosen?.range), actor };
  const loading = loadAuditLogs(admin.client, wanted, cursor);
  // Üyelerin adı kayıtlara bakılarak, modellerin adı kayıtlarla aynı anda okunur.
  const modelsLoading = source === "model" ? loadModelTargets(admin.client) : null;
  const loaded = await loading;
  if (loaded.status === "bad-cursor") redirect(address());
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service={SERVICES[source]}
        status={loaded.status}
        title={TITLE}
        retryHref={address()}
      />
    );
  }
  const [targets, actors, rate] = await Promise.all([
    modelsLoading ?? loadTargets(source, admin.client, loaded.logs),
    loadActorNames(admin.client, loaded.logs, admin.userId),
    source === "billing" ? loadCreditRate(admin.client) : null,
  ]);
  const people = await choicesFor(loaded.logs, actors);
  const isFiltered = Object.keys(filters).length > 0;
  return (
    <Panel current={HREF} title={TITLE} description={DESCRIPTION}>
      {topOf(people)}
      {isFiltered && loaded.logs.length === 0 ? (
        <NothingFound clearHref={tabHref} />
      ) : (
        <AuditList
          logs={loaded.logs}
          userId={admin.userId}
          actors={actors}
          targets={targets}
          rate={rate}
        />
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

function queryOf(
  source: AuditQuery["source"],
  topic: string | string[] | undefined,
  range?: DateRange,
): AuditQuery {
  if (source === "media-jobs") return { source, range };
  if (source === "chat") return { source, range, topic: chosenIn(CHAT_TOPICS, topic)?.value };
  if (source === "account") return { source, range, topic: chosenIn(ACCOUNT_TOPICS, topic)?.value };
  if (source === "billing") return { source, range, topic: chosenIn(BILLING_TOPICS, topic)?.value };
  return { source, range, topic: chosenIn(MODEL_TOPICS, topic)?.value };
}

// Şikâyetin adı yoktur, listede mesajın kısa kimliği yazar.
function loadTargets(
  source: AuditQuery["source"],
  client: ReturnType<typeof gatewayClient>,
  logs: AuditLog[],
): Promise<Targets> | Targets {
  if (source === "billing") return loadBillingTargets(client, logs);
  if (source === "account") return loadUserTargets(client, logs);
  return new Map();
}

// Model adları okunamazsa kayıtlar yine görünür.
async function loadModelTargets(client: ReturnType<typeof gatewayClient>): Promise<Targets> {
  const loaded = await loadModels(client);
  const models = loaded.status === "ready" ? loaded.models : [];
  return new Map(models.map(({ id, display_name: name }) => [id, { name }]));
}
