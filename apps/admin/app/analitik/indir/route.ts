// Analitik sayfasının raporlarını CSV olarak indirir. Satırlar ekrandaki tablolarla aynıdır.
import type { NextRequest } from "next/server";

import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { dayRows, modelRows, userRows } from "@/lib/analytics";
import type { gatewayClient } from "@/lib/bff";
import { type Cell, toCsv } from "@/lib/csv";
import { type DateRange, istanbulDay, rangeParams, readRange } from "@/lib/date-range";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { dayFile, modelFile, type Report, REPORTS, userFile } from "@/lib/report-files";
import { loadPerformance, loadWorkspaceUsage } from "@/lib/usage-analytics";
import { loadUsageSummary } from "@/lib/usage-summary";
import { readOwners } from "@/lib/workspace-owners";

const PAGE = "/analitik";

export async function GET(request: NextRequest) {
  const admin = await loadAdmin();
  // Sayfa giriş ekranını ya da yetki uyarısını kendisi gösterir.
  if (admin.access !== "ready") return goTo(PAGE);

  const query = Object.fromEntries(request.nextUrl.searchParams);
  const chosen = readRange(query, istanbulDay(new Date()));
  const report = REPORTS.find((name) => name === query.rapor);
  if ("error" in chosen || !report) return goTo(PAGE);

  const rows = await reportRows(admin.client, report, chosen.range);
  // Eksik okunan rapor dosyaya yazılmaz, dosyada bunu söyleyen bir uyarı olmazdı.
  if (!rows) return goTo(addressOf(PAGE, { ...rangeParams(chosen), indirme: "olmadi" }));
  const { from, to } = chosen.range;
  return new Response(toCsv(rows), {
    headers: {
      "content-type": "text/csv; charset=utf-8",
      "content-disposition": `attachment; filename="analitik-${report}-${from}_${to}.csv"`,
      "cache-control": "no-store",
    },
  });
}

const goTo = (location: string) => new Response(null, { status: 303, headers: { location } });

// Gereken verilerden biri okunamadıysa null döner.
async function reportRows(
  client: ReturnType<typeof gatewayClient>,
  report: Report,
  range: DateRange,
): Promise<Cell[][] | null> {
  const models = await loadModels(client);
  if (models.status !== "ready") return null;
  const fakes = models.models.filter(isFake).map(({ id }) => id);
  if (report === "kullanici") {
    const usage = await loadWorkspaceUsage(client, range, fakes);
    if (!usage) return null;
    const owners = await readOwners(
      client,
      usage.members.map((member) => member.workspace_id),
    );
    return owners && userFile(userRows(usage, owners));
  }
  const [loaded, speeds] = await Promise.all([
    loadUsageSummary(client, range, fakes),
    loadPerformance(client, range, fakes),
  ]);
  if (loaded.status !== "ready" || speeds.status !== "ready") return null;
  return report === "gun"
    ? dayFile(dayRows(loaded.summary, speeds.performance))
    : modelFile(modelRows(loaded.summary, speeds.performance, models.models));
}
