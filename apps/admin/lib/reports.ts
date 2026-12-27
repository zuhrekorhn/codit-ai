// Şikâyet edilen cevapları ve sayılarını chat servisinden okur. Sunucuda çalışır.
import type { AdminReport, ReportCount, ReportReason } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";
import { type LoadFailure, loadFailureOf } from "./load-failure";

const PAGE_SIZE = 50;

export const REPORTS_HREF = "/sikayetler";

// Tabloda sütun başlığı da oldukları için sitedeki adlardan kısalar. Sütunlar bu sırayla gelir.
export const REPORT_REASONS: Record<ReportReason, string> = {
  inaccurate: "Yanlış bilgi",
  harmful: "Tehlikeli",
  offensive: "Kırıcı ya da cinsel",
  illegal: "Yasa dışı",
  refused: "Gereksiz ret",
  other: "Başka bir neden",
};

// key adreste durur. Adreste yoksa ya da tanınmıyorsa ilki açılır.
export const REPORT_TABS = [
  { key: null, name: "Bakılmayanlar", isReviewed: false, empty: "Bakılmayan şikâyet yok." },
  { key: "bakilan", name: "Bakılanlar", isReviewed: true, empty: "Henüz bakılan şikâyet yok." },
  { key: "hepsi", name: "Hepsi", isReviewed: undefined, empty: "Henüz şikâyet yok." },
] as const;

type Client = ReturnType<typeof gatewayClient>;
// bad-cursor: adresteki imleç bozuk.
type LoadedReports =
  | { status: "ready"; reports: AdminReport[]; nextCursor: string | null }
  | { status: LoadFailure | "bad-cursor" };

export async function loadReports(
  client: Client,
  isReviewed: boolean | undefined,
  cursor?: string,
): Promise<LoadedReports> {
  try {
    const { data, response } = await client.GET("/v1/admin/chat/reports", {
      params: { query: { limit: PAGE_SIZE, is_reviewed: isReviewed, cursor } },
    });
    if (data) return { status: "ready", reports: data.items, nextCursor: data.next_cursor };
    if (response.status === 422) return { status: "bad-cursor" };
    return { status: loadFailureOf(response) };
  } catch (error) {
    logError("reports_load_failed", error);
    return { status: "unavailable" };
  }
}

// Okunamazsa null döner, liste yine görünür.
export async function loadReportCounts(client: Client): Promise<ReportCount[] | null> {
  try {
    const { data, response } = await client.GET("/v1/admin/chat/report-counts");
    if (!data) throw new Error(`report counts: ${response.status}`);
    return data.items;
  } catch (error) {
    logError("report_counts_load_failed", error);
    return null;
  }
}
