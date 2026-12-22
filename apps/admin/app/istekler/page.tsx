// Modellere giden isteklerin kayıtları. Mesajların içeriği burada yoktur, usage onu hiç almaz.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { RequestFilter } from "@/components/request-filter";
import { RequestList } from "@/components/request-list";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { filterParams, readFilters, REAL_MODELS } from "@/lib/request-filters";
import { loadUsageRequests } from "@/lib/usage-requests";

const TITLE = "API istek kayıtları";
const HREF = "/istekler";

export default async function Page({ searchParams }: PageProps<"/istekler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const filters = readFilters(query);
  const kept = filterParams(filters);
  const chosen = readRange(query, today);
  if ("error" in chosen) {
    const typed = typedRange(query);
    return (
      <Panel current={HREF} title={TITLE}>
        <RangePicker href={HREF} preset={null} typed={typed} today={today} kept={kept} />
        <Alert>{chosen.error}</Alert>
      </Panel>
    );
  }

  const { preset, range } = chosen;
  const address = (extra: Record<string, string> = {}) =>
    `${HREF}?${new URLSearchParams({ ...rangeParams(chosen), ...kept, ...extra })}`;
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const loadedModels = await loadModels(admin.client);
  // Modeller okunamadan sahteler ayrılamaz. Liste o zaman yanlış olurdu, hata göstermek daha doğru.
  if (loadedModels.status !== "ready" && filters.model === REAL_MODELS) {
    return (
      <LoadFailed current={HREF} status={loadedModels.status} title={TITLE} retryHref={address()} />
    );
  }
  const models = loadedModels.status === "ready" ? loadedModels.models : [];
  const fakes = models.filter(isFake).map(({ id }) => id);
  const loaded = await loadUsageRequests(admin.client, range, filters, fakes, cursor);
  if (loaded.status === "bad-cursor") redirect(address());
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={address()}
      />
    );
  }
  // Model adları okunamazsa kayıtlar yine görünür, adın yerinde kimlik yazar.
  const names = new Map(models.map((model) => [model.id, model.display_name]));
  const { requests, nextCursor } = loaded;
  return (
    <Panel
      current={HREF}
      title={TITLE}
      description={`${rangeText(range)}, Türkiye saatiyle. Mesajların içeriği burada görünmez.`}
    >
      <div className="flex flex-col gap-3">
        <RangePicker href={HREF} preset={preset} typed={range} today={today} kept={kept} />
        <RequestFilter
          href={HREF}
          filters={filters}
          rangeParams={rangeParams(chosen)}
          models={models}
        />
      </div>
      {requests.length > 0 ? (
        <RequestList requests={requests} names={names} fakes={new Set(fakes)} />
      ) : (
        <p>
          {Object.keys(kept).length > 0
            ? "Bu tarihlerde seçtiğin süzgeçlere uyan kayıt yok."
            : "Bu tarihlerde istek kaydı yok."}
        </p>
      )}
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={address()}>En yeni kayıtlar</Link>
          </Button>
        )}
        {nextCursor && (
          <Button asChild variant="outline">
            <Link href={address({ imlec: nextCursor })}>Daha eski kayıtlar</Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}
