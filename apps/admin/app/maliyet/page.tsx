// Maliyet: seçilen günlerde sağlayıcılara ne ödendiği, firmaya, modele ve ne için ödendiğine göre.
import Link from "next/link";

import type { AdminModel } from "@codit/api-client";
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { CostSummary } from "@/components/cost-summary";
import { ModelCosts, ProviderCosts } from "@/components/cost-tables";
import { DailyChart } from "@/components/daily-chart";
import { LoadFailed } from "@/components/load-failed";
import { MissingSpending } from "@/components/missing-spending";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { costsByProvider } from "@/lib/cost-breakdown";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake, PROVIDER_TEXT } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import type { Provider } from "@/lib/providers";
import { loadUsageSummary } from "@/lib/usage-summary";

const TITLE = "Maliyet";
const HREF = "/maliyet";
// Servis bir istekte en çok bu kadar modeli dışarıda bırakır (contracts/openapi/usage.yaml).
const MAX_WITHOUT = 100;

export default async function Page({ searchParams }: PageProps<"/maliyet">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const chosen = readRange(query, today);
  if ("error" in chosen) {
    return (
      <Panel current={HREF} title={TITLE}>
        <RangePicker href={HREF} preset={null} typed={typedRange(query)} today={today} />
        <Alert>{chosen.error}</Alert>
      </Panel>
    );
  }

  const { preset, range } = chosen;
  const params = rangeParams(chosen);
  const loadedModels = await loadModels(admin.client);
  const catalog = loadedModels.status === "ready" ? loadedModels.models : null;
  const provider = chosenProvider(query.firma, catalog);
  // Firma seçiliyse diğer firmaların modelleri de çıkarılır, günlük grafik de o firmanın olur.
  const without = (catalog ?? [])
    .filter((model) => (provider ? model.provider !== provider : isFake(model)))
    .map(({ id }) => id);
  const kept: Record<string, string> = provider ? { firma: provider } : {};
  const picker = (
    <RangePicker href={HREF} preset={preset} typed={range} today={today} kept={kept} />
  );
  if (without.length > MAX_WITHOUT) {
    return (
      <Panel current={HREF} title={TITLE}>
        {picker}
        <Alert>Katalogda çok model olduğu için bu döküm açılamıyor.</Alert>
      </Panel>
    );
  }

  const loaded = await loadUsageSummary(admin.client, range, without);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={addressOf(HREF, { ...params, ...kept })}
      />
    );
  }
  const { days, last_record_at: lastRecordAt } = loaded.summary;
  const known = new Set(catalog?.map(({ id }) => id));
  // Modeli belli olmayan kayıtlar her firmanın cevabında gelir, hiçbirine sayılmaz.
  const models = provider
    ? loaded.summary.models.filter(({ model_id: id }) => id !== null && known.has(id))
    : loaded.summary.models;
  const total = models.reduce((sum, model) => sum + model.total_cost, 0);
  // Firma seçiliyken grafikte firması belli olmayan tutar da kalmışsa grafik yanlış olur.
  const isChartRight = total === loaded.summary.totals.total_cost;
  return (
    <Panel current={HREF} title={TITLE} description={`${rangeText(range)}, Türkiye saatiyle`}>
      {picker}
      {!catalog && (
        <Alert>
          Modeller okunamadığı için firma ve tür dökümü gösterilemiyor. Toplama sahte modeller de
          girdi.
        </Alert>
      )}
      {provider && (
        <p className="text-sm">
          Yalnızca {PROVIDER_TEXT[provider]} gösteriliyor.{" "}
          <Link href={addressOf(HREF, params)} className="underline underline-offset-4">
            Bütün firmaları göster
          </Link>
        </p>
      )}
      <CostSummary
        models={models}
        catalog={catalog}
        provider={provider && PROVIDER_TEXT[provider]}
        rangeParams={params}
      />
      {models.length === 0 && <p>Bu tarihlerde kullanım kaydı yok.</p>}
      {total > 0 && days.length > 1 && isChartRight && (
        <DailyChart key={`${range.from} ${range.to} ${provider}`} days={days} today={today} />
      )}
      {!provider && catalog && models.length > 0 && (
        <ProviderCosts
          costs={costsByProvider(models, catalog)}
          total={total}
          hrefOf={(firma) => addressOf(HREF, { ...params, firma })}
        />
      )}
      {models.length > 0 && (
        <ModelCosts models={models} catalog={catalog} total={total} rangeParams={params} />
      )}
      <MissingSpending range={range} today={today} lastRecordAt={lastRecordAt} />
    </Panel>
  );
}

// Tanınmayan ya da katalogda modeli olmayan firma yok sayılır, sayfa bütün firmalarla açılır.
// Sahte modellerin harcaması gerçek değildir, bu sayfada seçilemez.
function chosenProvider(
  wanted: string | string[] | undefined,
  catalog: AdminModel[] | null,
): Provider | null {
  const found = catalog?.find((model) => model.provider === wanted && !isFake(model));
  return found?.provider ?? null;
}
