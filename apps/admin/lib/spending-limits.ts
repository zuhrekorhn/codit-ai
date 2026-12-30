// Günlük harcama sınırlarını okur ve değiştirir. Tarayıcıda çalışır.
import type { SpendingLimit, SpendingLimits } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import { countIn, rangeOf } from "./count-form";
import { failureOf, TIMEOUT_MS } from "./failure";
import { microCents } from "./price-form";

// Servisin kabul ettiği en yüksek sınır: 1.000 dolar (billing.yaml).
const MAX_COST = 100_000_000_000;

const FAILED = {
  401: "Oturumun bitmiş, sınırlar değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const CHANGED = "Sınırları sen yazarken başka biri değiştirdi, hiçbir şey kaydedilmedi.";
const UNKNOWN =
  "Sonuç alınamadı, sınırlar değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değerlere bak.";

export const LIMIT_FIELDS = [
  { name: "total_limit_cost", label: "Genel sınır" },
  { name: "free_limit_cost", label: "Ücretsiz kullanım sınırı" },
  { name: "free_workspace_limit_cost", label: "Bir üyenin hoş geldin kredisiyle sınırı" },
] as const;
export type LimitName = (typeof LIMIT_FIELDS)[number]["name"];
export type NewLimits = Record<LimitName, number>;

// Her üyeye ayrı uygulanan iki sayı. Aralıkları servisin kabul ettiği aralıktır (billing.yaml).
export const MEMBER_FIELDS = [
  {
    name: "max_open_answers",
    label: "Bir üyenin aynı anda alabileceği cevap",
    note: "Hazırlanan görseller de sayılır.",
    min: 1,
    max: 20,
  },
  {
    name: "workspace_share_percent",
    label: "Bir üyenin genel sınırdan günlük payı (%)",
    note: "100 yazarsan bu sınır kapanır ve tek bir üye genel sınırın hepsini kullanabilir.",
    min: 10,
    max: 100,
  },
] as const;
type MemberLimits = Record<(typeof MEMBER_FIELDS)[number]["name"], number>;
type LimitsRequest = NewLimits & MemberLimits;

export const currentLimits = (limits: SpendingLimits): NewLimits => ({
  total_limit_cost: limits.total.limit_cost,
  free_limit_cost: limits.free.limit_cost,
  free_workspace_limit_cost: limits.free_workspace_limit_cost,
});

// Okunamazsa null.
export async function readSpendingLimits(): Promise<SpendingLimits | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/billing/spending-limits", {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    return data ?? null;
  } catch {
    return null;
  }
}

// Yazı geçersizse hatayı döner.
export function limitCost(text: string): number | string {
  const cost = microCents(text.trim());
  return typeof cost === "number" && cost > MAX_COST ? "En fazla 1000 dolar yaz." : cost;
}

export function readLimits(form: FormData): { request: LimitsRequest } | { errors: FieldErrors } {
  const errors: FieldErrors = {};
  const limits: Partial<LimitsRequest> = {};
  for (const { name } of LIMIT_FIELDS) {
    const cost = limitCost(String(form.get(name) ?? ""));
    if (typeof cost === "string") errors[name] = cost;
    else limits[name] = cost;
  }
  for (const { name, min, max } of MEMBER_FIELDS) {
    const count = countIn(String(form.get(name) ?? ""), min, max);
    if (count === null) errors[name] = `${rangeOf(min, max)} yaz.`;
    else limits[name] = count;
  }
  if (Object.keys(errors).length > 0) return { errors };
  const request = limits as LimitsRequest;
  if (request.free_limit_cost > request.total_limit_cost) {
    errors.free_limit_cost = "Genel sınırdan yüksek olamaz.";
  }
  if (request.free_workspace_limit_cost > request.free_limit_cost) {
    errors.free_workspace_limit_cost = "Ücretsiz kullanım sınırından yüksek olamaz.";
  }
  return Object.keys(errors).length > 0 ? { errors } : { request };
}

// Yeni sınırların bugün neyi durduracağı.
export function warningsOf(current: SpendingLimits, next: Partial<NewLimits>): string[] {
  const {
    total_limit_cost: total,
    free_limit_cost: free,
    free_workspace_limit_cost: member,
  } = next;
  if (stops(total, current.total)) {
    return [
      total === 0
        ? "Genel sınır 0 olunca hiç kimse yeni mesaj yazamaz."
        : "Bugünkü harcama yeni genel sınırı doldurmuş. Gece yarısına kadar hiç kimse yeni mesaj yazamaz.",
    ];
  }
  if (stops(free, current.free)) {
    return [
      free === 0
        ? "Ücretsiz sınır 0 olunca misafirler ve hoş geldin kredisi kullanan üyeler yazamaz."
        : "Bugünkü ücretsiz harcama yeni sınırı doldurmuş. Misafirler ve hoş geldin kredisi kullanan üyeler gece yarısına kadar yazamaz.",
    ];
  }
  return member === 0 ? ["Üye sınırı 0 olunca hoş geldin kredisi kullanılamaz."] : [];
}

const stops = (limit: number | undefined, { spent_cost, reserved_cost }: SpendingLimit) =>
  limit !== undefined && spent_cost + reserved_cost >= limit;

// seenAt: penceredeki sınırların değiştiği an. Metin olarak aynen geri gider, Date'e çevrilseydi
// mikrosaniyesi kaybolurdu. O arada değişmişlerse yeni sınırlar okunup onNewLimits'e verilir.
export async function saveLimits(
  limits: LimitsRequest,
  seenAt: string,
  onNewLimits: (limits: SpendingLimits) => void,
): Promise<Outcome> {
  try {
    const { error, response } = await browserClient().PUT("/v1/admin/billing/spending-limits", {
      body: { ...limits, updated_at: seenAt },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { done: "Sınırlar değişti ve hemen geçerli oldu." };
    if (response.status >= 500) return { unknown: UNKNOWN };
    if (error?.code === "spending_limits_changed") return await showNewLimits(onNewLimits);
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}

async function showNewLimits(onNewLimits: (limits: SpendingLimits) => void): Promise<Outcome> {
  const limits = await readSpendingLimits();
  if (limits) onNewLimits(limits);
  const next = limits
    ? "Kutularda artık yeni değerler var. Değişikliğini yeniden yaz."
    : "Yeni değerler okunamadı. Pencereyi kapatıp yeniden aç.";
  return { failure: { text: `${CHANGED} ${next}`, signedOut: false } };
}
