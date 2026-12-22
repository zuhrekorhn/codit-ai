// Analitik ve raporlar: istekler ne kadar sürdü, neden hata verdi, kim ne kadar kullandı.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { AnalyticsChart } from "@/components/analytics-chart";
import { AnalyticsSummary } from "@/components/analytics-summary";
import { FailureReport, ModelReport, UserReport } from "@/components/analytics-tables";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { loadAdmin } from "@/lib/admin";
import { dayRows, modelRows, userRows } from "@/lib/analytics";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadPerformance, loadWorkspaceUsage } from "@/lib/usage-analytics";
import { loadUsageSummary } from "@/lib/usage-summary";
import { readOwners } from "@/lib/workspace-owners";

const TITLE = "Analitik ve raporlar";
const HREF = "/analitik";

export default async function Page({ searchParams }: PageProps<"/analitik">) {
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

  const { client } = admin;
  const { preset, range } = chosen;
  const params = rangeParams(chosen);
  const loadedModels = await loadModels(client);
  const catalog = loadedModels.status === "ready" ? loadedModels.models : [];
  // Sahte modeller Dashboard'da da sayılmaz.
  const fakes = catalog.filter(isFake).map(({ id }) => id);
  const [loaded, speeds, workspaces] = await Promise.all([
    loadUsageSummary(client, range, fakes),
    loadPerformance(client, range, fakes),
    loadWorkspaceUsage(client, range, fakes),
  ]);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={HREF}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={`${HREF}?${new URLSearchParams(params)}`}
      />
    );
  }
  const owners =
    workspaces &&
    (await readOwners(
      client,
      workspaces.members.map((member) => member.workspace_id),
    ));
  const { summary } = loaded;
  const performance = speeds.status === "ready" ? speeds.performance : null;
  const models = modelRows(summary, performance, catalog);
  const hasRequests = summary.totals.request_count > 0;
  return (
    <Panel current={HREF} title={TITLE} description={`${rangeText(range)}, Türkiye saatiyle`}>
      <RangePicker href={HREF} preset={preset} typed={range} today={today} />
      {query.indirme === "olmadi" && (
        <Alert>
          Rapor indirilemedi. Biraz sonra ya da daha kısa bir aralıkla tekrar dener misin?
        </Alert>
      )}
      {loadedModels.status !== "ready" && (
        <Alert>Modeller okunamadığı için sahte modeller de bu sayılara girdi.</Alert>
      )}
      {speeds.status === "too-slow" && (
        <Alert>Bu aralığın süreleri hesaplanamadı. Daha kısa bir aralık seç.</Alert>
      )}
      {speeds.status === "unavailable" && (
        <Alert>Süreler ve hata nedenleri şu an okunamıyor.</Alert>
      )}
      <AnalyticsSummary totals={summary.totals} performance={performance} />
      {!hasRequests && <p>Bu tarihlerde kullanıcıların isteği yok.</p>}
      {hasRequests && summary.days.length > 1 && (
        <AnalyticsChart
          key={`${range.from} ${range.to}`}
          days={dayRows(summary, performance)}
          today={today}
          rangeParams={params}
        />
      )}
      {models.length > 0 && <ModelReport rows={models} rangeParams={params} />}
      {performance && performance.failures.length > 0 && (
        <FailureReport failures={performance.failures} models={models} rangeParams={params} />
      )}
      {!workspaces && <Alert>Kullanıcı dökümü şu an okunamıyor.</Alert>}
      {workspaces && hasRequests && (
        <UserReport rows={userRows(workspaces, owners)} rangeParams={params} />
      )}
    </Panel>
  );
}
