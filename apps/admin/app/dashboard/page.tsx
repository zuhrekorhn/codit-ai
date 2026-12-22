// Panelin ilk sayfası: seçilen günlerde ne harcandı ve nereye gitti.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { DailyChart } from "@/components/daily-chart";
import { LoadFailed } from "@/components/load-failed";
import { MissingSpending } from "@/components/missing-spending";
import { ModelSpending } from "@/components/model-spending";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { SpendingSummary } from "@/components/spending-summary";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadUsageSummary } from "@/lib/usage-summary";
import { hasRecords } from "@/lib/usage-text";

const TITLE = "Dashboard";
const HREF = "/dashboard";

export default async function Page({ searchParams }: PageProps<"/dashboard">) {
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

  const { preset, range, previous } = chosen;
  const [loaded, earlier, loadedModels] = await Promise.all([
    loadUsageSummary(admin.client, range),
    loadUsageSummary(admin.client, previous),
    loadModels(admin.client),
  ]);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={`${HREF}?${new URLSearchParams(rangeParams(chosen))}`}
      />
    );
  }
  const { totals, days, models, last_record_at: lastRecordAt } = loaded.summary;
  // Model adları okunamazsa harcama yine görünür, adın yerinde kimlik yazar.
  const catalog = loadedModels.status === "ready" ? loadedModels.models : [];
  const names = new Map(catalog.map((model) => [model.id, model.display_name]));
  const fakes = new Set(catalog.filter(isFake).map(({ id }) => id));
  const fakeCost = models
    .filter(({ model_id: id }) => id !== null && fakes.has(id))
    .reduce((sum, { total_cost }) => sum + total_cost, 0);
  return (
    <Panel current={HREF} title={TITLE} description={`${rangeText(range)}, Türkiye saatiyle`}>
      <RangePicker href={HREF} preset={preset} typed={range} today={today} />
      {!hasRecords(totals) && <p>Bu tarihlerde kullanım kaydı yok.</p>}
      <SpendingSummary
        totals={totals}
        fakeCost={fakeCost}
        previous={earlier.status === "ready" ? earlier.summary.totals : null}
        previousText={rangeText(previous)}
        rangeParams={rangeParams(chosen)}
      />
      {/* Tek günün grafiği tek çubuk olurdu, o sayı yukarıda zaten yazıyor. */}
      {hasRecords(totals) && days.length > 1 && (
        <DailyChart key={`${range.from} ${range.to}`} days={days} today={today} />
      )}
      {models.length > 0 && (
        <ModelSpending models={models} total={totals.total_cost} names={names} fakes={fakes} />
      )}
      <MissingSpending range={range} today={today} lastRecordAt={lastRecordAt} />
    </Panel>
  );
}
