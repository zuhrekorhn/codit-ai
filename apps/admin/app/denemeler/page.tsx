// Dashboard'daki "Denemeler ve kontroller" tutarının ayrıntısı: hangi işe ve ölçüme ne harcandı.
import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RangePicker } from "@/components/range-picker";
import { TrialTables } from "@/components/trial-tables";
import { loadAdmin } from "@/lib/admin";
import { istanbulDay, rangeParams, rangeText, readRange, typedRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { loadTrialUsage } from "@/lib/trial-usage";
import { spentText } from "@/lib/usage-text";

const TITLE = "Denemeler ve kontroller";
const HREF = "/denemeler";
// Menüde ayrı satırı yok, Dashboard'dan açılır.
const PARENT = "/dashboard";

export default async function Page({ searchParams }: PageProps<"/denemeler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const today = istanbulDay(new Date());
  const chosen = readRange(query, today);
  if ("error" in chosen) {
    return (
      <Panel current={PARENT} back={{ href: PARENT, name: "Dashboard" }} title={TITLE}>
        <RangePicker href={HREF} preset={null} typed={typedRange(query)} today={today} />
        <Alert>{chosen.error}</Alert>
      </Panel>
    );
  }

  const { preset, range } = chosen;
  const params = rangeParams(chosen);
  const loadedModels = await loadModels(admin.client);
  const catalog = loadedModels.status === "ready" ? loadedModels.models : [];
  // Dashboard sahte modelleri saymaz. Aynı tutar çıksın diye burada da sayılmazlar.
  const fakes = catalog.filter(isFake).map(({ id }) => id);
  const loaded = await loadTrialUsage(admin.client, range, fakes);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={PARENT}
        service="Kullanım"
        status={loaded.status}
        title={TITLE}
        retryHref={`${HREF}?${new URLSearchParams(params)}`}
      />
    );
  }
  const { trials } = loaded;
  const total = {
    total_cost: trials.reduce((sum, trial) => sum + trial.total_cost, 0),
    unknown_cost_count: trials.reduce((sum, trial) => sum + trial.unknown_cost_count, 0),
  };
  return (
    <Panel
      current={PARENT}
      back={{ href: `${PARENT}?${new URLSearchParams(params)}`, name: "Dashboard" }}
      title={TITLE}
      description={`${rangeText(range)}, Türkiye saatiyle. Kullanıcıların istekleri burada yoktur.`}
    >
      <RangePicker href={HREF} preset={preset} typed={range} today={today} />
      {loadedModels.status !== "ready" && (
        <Alert>Modeller okunamadığı için sahte modeller de bu sayılara girdi.</Alert>
      )}
      {trials.length === 0 ? (
        <p>Bu tarihlerde deneme ya da kontrol yok.</p>
      ) : (
        <>
          <p className="text-4xl font-semibold tracking-tight">{spentText(total)}</p>
          <TrialTables
            trials={trials}
            rangeParams={params}
            onlyReal={loadedModels.status === "ready"}
          />
        </>
      )}
    </Panel>
  );
}
