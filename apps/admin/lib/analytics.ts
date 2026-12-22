// Analitik sayfasının satırları. Ekrandaki tablolar ve inen dosyalar aynı satırları kullanır.
import type {
  AdminModel,
  Speed,
  UsageCounts,
  UsagePerformance,
  UsageSummary,
  WorkspaceUsage,
} from "@codit/api-client";

import type { Owner } from "./workspace-owners";

const NO_SPEED: Speed = { measured_count: 0, p50_ms: null, p95_ms: null };

// Süreler okunamadıysa performance null gelir, sayılar yine görünür.
export type DayRow = { date: string; requests: number; failed: number; chat: Speed; media: Speed };

export function dayRows(summary: UsageSummary, performance: UsagePerformance | null): DayRow[] {
  const speeds = new Map(performance?.days.map((day) => [day.date, day]));
  return summary.days.map((day) => ({
    date: day.date,
    requests: day.request_count,
    failed: day.failed_count,
    chat: speeds.get(day.date)?.chat ?? NO_SPEED,
    media: speeds.get(day.date)?.media ?? NO_SPEED,
  }));
}

// id null: model seçilmeden oluşan hatalar.
export type ModelRow = {
  id: string | null;
  name: string;
  requests: number;
  failed: number;
  speed: Speed;
};

// Yalnızca kullanıcıların istek yaptığı modeller, en çok kullanılan üstte.
export function modelRows(
  summary: UsageSummary,
  performance: UsagePerformance | null,
  catalog: AdminModel[],
): ModelRow[] {
  const names = new Map(catalog.map((model) => [model.id, model.display_name]));
  const speeds = new Map(performance?.models.map((model) => [model.model_id, model]));
  return summary.models
    .filter((model) => model.request_count > 0)
    .map(({ model_id: id, request_count: requests, failed_count: failed }) => ({
      id,
      name: id === null ? "Model seçilmeden hata verenler" : (names.get(id) ?? id),
      requests,
      failed,
      speed: (id !== null && speeds.get(id)) || NO_SPEED,
    }))
    .sort((one, other) => other.requests - one.requests);
}

// userId yalnızca adı bilinen üyede vardır, satır onun sayfasına bağlanır.
export type UserRow = { name: string; userId?: string } & UsageCounts;

// owners null ise adlar okunamadı, yerinde çalışma alanının kimliği yazar.
export function userRows(usage: WorkspaceUsage, owners: Map<string, Owner> | null): UserRow[] {
  const members: UserRow[] = [];
  let deleted = usage.deleted;
  for (const { workspace_id: id, ...counts } of usage.members) {
    const owner = owners?.get(id);
    // Hesap silinmiş ama usage bunu henüz duymamış olabilir. Adı ekrana ve dosyaya çıkmaz.
    if (owner?.is_deleted) deleted = add(deleted, counts);
    else members.push({ name: owner?.display_name ?? id, userId: owner?.user_id, ...counts });
  }
  const { member_count: others, ...otherCounts } = usage.other_members;
  return [
    ...members,
    { name: `Diğer ${others} üye`, ...otherCounts },
    { name: "Misafirler", ...usage.trial },
    { name: "Silinmiş hesaplar", ...deleted },
  ].filter((row) => row.request_count > 0);
}

const add = (one: UsageCounts, other: UsageCounts): UsageCounts => ({
  request_count: one.request_count + other.request_count,
  failed_count: one.failed_count + other.failed_count,
  total_cost: one.total_cost + other.total_cost,
});
