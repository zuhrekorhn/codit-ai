// Önbellek yönetimi: tekrar gönderilen metnin ne kadarı ucuza okundu, bu ne kazandırdı.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { CacheChart } from "@/components/cache-chart";
import { CacheModels } from "@/components/cache-models";
import { CacheSummary } from "@/components/cache-summary";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadUsageSummary } from "@/lib/usage-summary";

const TITLE = "Önbellek yönetimi";
const HREF = "/onbellek";

export default async function Page({ searchParams }: PageProps<"/onbellek">) {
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
  const loadedModels = await loadModels(admin.client);
  const catalog = loadedModels.status === "ready" ? loadedModels.models : null;
  // Sahte modellerin önbelleği yoktur, oranı olduğundan düşük gösterirlerdi.
  const fakes = (catalog ?? []).filter(isFake).map(({ id }) => id);
  const [loaded, earlier] = await Promise.all([
    loadUsageSummary(admin.client, range, fakes),
    loadUsageSummary(admin.client, previous, fakes),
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
  const { totals, days, models } = loaded.summary;
  const hasAnswers = totals.cacheable_input_tokens > 0;
  return (
    <Panel current={HREF} title={TITLE} description={`${rangeText(range)}, Türkiye saatiyle`}>
      <RangePicker href={HREF} preset={preset} typed={range} today={today} />
      {!catalog && (
        <Alert>
          Modeller okunamadığı için sahte modeller de bu sayılara girdi, oran olduğundan düşük
          görünebilir.
        </Alert>
      )}
      <HowItWorks />
      {!hasAnswers && <p>Bu tarihlerde önbellek sayısı bilinen cevap yok.</p>}
      {hasAnswers && (
        <CacheSummary
          totals={totals}
          previous={earlier.status === "ready" ? earlier.summary.totals : null}
          previousText={rangeText(previous)}
        />
      )}
      {hasAnswers && days.length > 1 && (
        <CacheChart key={`${range.from} ${range.to}`} days={days} today={today} />
      )}
      {hasAnswers && <CacheModels models={models} catalog={catalog} />}
    </Panel>
  );
}

function HowItWorks() {
  return (
    <div className="flex max-w-3xl flex-col gap-1 text-sm text-muted-foreground">
      <p className="text-foreground">
        Önbellek kendiliğinden çalışır, buradan ayarlaman gereken bir şey yok.
      </p>
      <p>
        Bir sohbette her yeni soruyla eski mesajlar da modele yeniden gönderilir. Sağlayıcı bu
        tekrarları önbelleğinden indirimli okur. İlk mesajda ve kısa sohbetlerde tekrar eden metin
        olmadığı ya da çok kısa kaldığı için indirim olmaz. Düşük oran bu yüzden tek başına arıza
        değildir.
      </p>
    </div>
  );
}
