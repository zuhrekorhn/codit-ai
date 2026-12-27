// Üyelerin şikâyet ettiği cevaplar. Cevabın ve sohbetin içeriği burada görünmez.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";
import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { ReportCounts } from "@/components/report-counts";
import { ReportList } from "@/components/report-list";
import { Tabs } from "@/components/tabs";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { loadModels } from "@/lib/models";
import { loadReportCounts, loadReports, REPORT_TABS, REPORTS_HREF } from "@/lib/reports";
import { readOwners } from "@/lib/workspace-owners";

const TITLE = "Şikâyetler";

const paramsOf = ({ key }: { key: string | null }): Record<string, string> =>
  key ? { durum: key } : {};

export default async function Page({ searchParams }: PageProps<"/sikayetler">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const query = await searchParams;
  const tab = REPORT_TABS.find(({ key }) => key !== null && key === query.durum) ?? REPORT_TABS[0];
  const cursor = typeof query.imlec === "string" ? query.imlec : undefined;
  const address = (extra: Record<string, string> = {}) =>
    addressOf(REPORTS_HREF, { ...paramsOf(tab), ...extra });
  const [loaded, counts, models] = await Promise.all([
    loadReports(admin.client, tab.isReviewed, cursor),
    loadReportCounts(admin.client),
    loadModels(admin.client),
  ]);
  if (loaded.status === "bad-cursor") redirect(address());
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={REPORTS_HREF}
        service="Sohbet"
        status={loaded.status}
        title={TITLE}
        retryHref={address()}
      />
    );
  }
  const { reports, nextCursor } = loaded;
  const workspaces = [...new Set(reports.map((report) => report.workspace_id))];
  const owners = await readOwners(admin.client, workspaces);
  // Model adları okunamazsa şikâyetler yine görünür, adın yerinde kimlik yazar.
  const known = models.status === "ready" ? models.models : [];
  const names = new Map(known.map((model) => [model.id, model.display_name]));
  return (
    <Panel
      current={REPORTS_HREF}
      title={TITLE}
      description="Üyelerin şikâyet ettiği cevaplar. Cevabın kendisi burada görünmez."
    >
      {counts === null && <Alert>Modellere göre sayılar şu an okunamadı.</Alert>}
      {counts !== null && counts.length > 0 && <ReportCounts counts={counts} names={names} />}
      <Tabs
        name="Şikâyetlerin durumu"
        current={address()}
        items={REPORT_TABS.map((item) => ({
          href: addressOf(REPORTS_HREF, paramsOf(item)),
          name: item.name,
        }))}
      />
      {reports.length > 0 ? (
        <ReportList reports={reports} names={names} owners={owners} />
      ) : (
        <p className="text-sm">{tab.empty}</p>
      )}
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={address()}>En yeni şikâyetler</Link>
          </Button>
        )}
        {nextCursor && (
          <Button asChild variant="outline">
            <Link href={address({ imlec: nextCursor })}>Daha eski şikâyetler</Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}
