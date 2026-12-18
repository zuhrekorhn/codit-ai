// Panelin ilk sayfası: seçilen günlerde ne harcandı ve nereye gitti.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { MissingSpending } from "@/components/missing-spending";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { SpendingSummary } from "@/components/spending-summary";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeText, readRange } from "@/lib/date-range";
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
    const typed = { from: text(query.baslangic), to: text(query.bitis) };
    return (
      <Panel current={HREF} title={TITLE}>
        <RangePicker href={HREF} preset={null} typed={typed} today={today} />
        <Alert>{chosen.error}</Alert>
      </Panel>
    );
  }

  const { preset, range, previous } = chosen;
  const [loaded, earlier] = await Promise.all([
    loadUsageSummary(admin.client, range),
    loadUsageSummary(admin.client, previous),
  ]);
  if (loaded.status !== "ready") {
    const retryHref = `${HREF}?${preset ? `aralik=${preset}` : `baslangic=${range.from}&bitis=${range.to}`}`;
    return (
      <LoadFailed
        current={HREF}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={retryHref}
      />
    );
  }
  const { totals, last_record_at: lastRecordAt } = loaded.summary;
  return (
    <Panel current={HREF} title={TITLE} description={`${rangeText(range)}, Türkiye saatiyle`}>
      <RangePicker href={HREF} preset={preset} typed={range} today={today} />
      {!hasRecords(totals) && <p>Bu tarihlerde kullanım kaydı yok.</p>}
      <SpendingSummary
        totals={totals}
        previous={earlier.status === "ready" ? earlier.summary.totals : null}
        previousText={rangeText(previous)}
      />
      <MissingSpending range={range} today={today} lastRecordAt={lastRecordAt} />
    </Panel>
  );
}

const text = (value: string | string[] | undefined) =>
  typeof value === "string" ? value : undefined;
