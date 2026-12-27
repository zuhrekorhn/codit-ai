// Aylık planlar ve ek kredi paketleri. Sunucuda okunur, tarayıcıdan kaydedilir.
import {
  type CreditPack,
  type CreditsPerUsd,
  millicreditsOf,
  type NewPlan,
  type Plan,
} from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import { logError } from "@codit/bff/log";

import type { FieldErrors, Outcome } from "@/components/operation-dialog";

import type { gatewayClient } from "./bff";
import { RATE_CHANGED } from "./credit-rate";
import { creditNumber } from "./credit-text";
import { type Failure, failureOf, TIMEOUT_MS } from "./failure";
import { rangeText, wholeCredits } from "./grant-credits";
import { microCents } from "./price-form";
import { usdText } from "./price-text";

export const OFFERS_HREF = "/paketler";
export type OfferKind = "plan" | "credit_pack";
// Ek paketin özelliği yoktur.
export type Offer = CreditPack & { features?: Plan["features"] };
export type Menu<Item extends Offer = Offer> = { items: Item[]; credits_per_usd: CreditsPerUsd };

const MICRO_CENTS_PER_CENT = 1_000_000;
const MICRO_CENTS_PER_MILLICREDIT = 100;
// Servis bundan pahalı ve bundan çok kredili kaydı kabul etmez (billing.yaml).
const MAX_USD = 1000;
export const NAME_MAX_LENGTH = 50;
// Fiyattan %20 KDV ve ödeme komisyonu düşünce yaklaşık bu kadarı kalır. Komisyon varsayımdır.
export const NET_PERCENT = 78;

// Sunucuda çalışır. Okunamayan menü null olur, diğeri yine görünür.
export async function loadMenus(client: ReturnType<typeof gatewayClient>) {
  const [plans, packs] = await Promise.all([
    menuOf(client.GET("/v1/admin/billing/plans")),
    menuOf(client.GET("/v1/admin/billing/credit-packs")),
  ]);
  return { plans, packs };
}

async function menuOf<T>(request: Promise<{ data?: T | undefined; response: Response }>) {
  try {
    const { data, response } = await request;
    if (data === undefined) throw new Error(`offers: ${response.status}`);
    return data;
  } catch (error) {
    logError("offers_load_failed", error);
    return null;
  }
}

export const priceCostOf = (cents: number) => cents * MICRO_CENTS_PER_CENT;
export const creditCostOf = (millicredits: number) => millicredits * MICRO_CENTS_PER_MILLICREDIT;

// Kredinin tamamı harcanırsa bize kalan. Zararda eksidir.
export const marginOf = (cents: number, millicredits: number) =>
  (priceCostOf(cents) * NET_PERCENT) / 100 - creditCostOf(millicredits);

export const marginText = (margin: number) =>
  margin < 0 ? `−${usdText(-margin)}` : usdText(margin);

// Formdaki fiyat, dolar cent olarak. Geçersizse hatanın yazısı.
export function priceCents(text: string): number | string {
  const cost = microCents(text.trim());
  if (typeof cost === "string") return cost;
  if (cost % MICRO_CENTS_PER_CENT !== 0) return "Virgülden sonra en fazla 2 basamak yaz.";
  const cents = cost / MICRO_CENTS_PER_CENT;
  if (cents < 1 || cents > MAX_USD * 100) return "0,01 ile 1000 dolar arasında bir fiyat yaz.";
  return cents;
}

export const creditRange = (rate: number) => rangeText(rate, MAX_USD);

// Kutuda ilk görünen kredi. Oran değiştiyse küsurlu olabilir.
export const creditInput = (offer: Offer, rate: number) => creditNumber(offer.millicredits, rate);

// Krediye dokunulmadıysa eldeki değer olduğu gibi kalır.
export function typedMillicredits(text: string, offer: Offer | null, rate: CreditsPerUsd) {
  if (offer && text === creditInput(offer, rate)) return offer.millicredits;
  const credits = wholeCredits(text, rate, MAX_USD);
  return credits === null ? null : millicreditsOf(credits, rate);
}

export function readOffer(
  form: FormData,
  offer: Offer | null,
  rate: CreditsPerUsd,
): { request: NewPlan } | { errors: FieldErrors } {
  const errors: FieldErrors = {};
  const name = String(form.get("name") ?? "").trim();
  if (!name) errors.name = "Bir ad yaz.";
  const cents = priceCents(String(form.get("price") ?? ""));
  if (typeof cents === "string") errors.price = cents;
  const millicredits = typedMillicredits(String(form.get("credits") ?? ""), offer, rate);
  if (millicredits === null) errors.credits = `${creditRange(rate)} yaz.`;
  if (!name || typeof cents === "string" || millicredits === null) return { errors };

  const isActive = form.get("is_active") !== null;
  if (isActive && creditCostOf(millicredits) >= priceCostOf(cents)) {
    const cost = usdText(creditCostOf(millicredits));
    return {
      errors: {
        credits: `Bu kredi bize ${cost} harcatabilir, fiyat bundan yüksek olmalı. Bu haliyle yalnızca satışa kapalı kaydedebilirsin.`,
      },
    };
  }
  return {
    request: {
      name,
      price_usd_cents: cents,
      millicredits,
      features: form.get("image") === null ? [] : ["image"],
      is_active: isActive,
      credits_per_usd: rate,
    },
  };
}

const CHANGED =
  "Bu kaydı sen yazarken başka biri değiştirdi, hiçbir şey kaydedilmedi. Pencereyi kapatıp yeniden aç.";
const CODES: Record<string, string> = {
  plan_changed: CHANGED,
  credit_pack_changed: CHANGED,
  credit_rate_changed: RATE_CHANGED,
  credits_exceed_price: "Kredisi fiyatından pahalıya gelen paket satışa açılamaz.",
};
const NAME_TAKEN =
  "Bu ad kullanılıyor. Az önce sonuç alamadıysan kaydın eklenmiş olabilir, pencereyi kapatıp listeye bak.";
const FAILED = {
  401: "Oturumun bitmiş, hiçbir şey kaydedilmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değerleri kabul etmedi.",
};
const UNKNOWN = "Sonuç alınamadı, kaydedilmiş olabilir. Tekrar dene ya da kapatıp listeye bak.";

// offer null ise yeni kayıt eklenir.
export async function saveOffer(
  kind: OfferKind,
  offer: Offer | null,
  content: NewPlan,
): Promise<Outcome> {
  try {
    const { error, response } = await request(kind, offer, content);
    if (response.ok) return { done: `"${content.name}" kaydedildi.` };
    if (response.status >= 500) return { unknown: UNKNOWN };
    const code = error?.code ?? "";
    if (code.endsWith("_name_taken")) return { errors: { name: NAME_TAKEN } };
    const failure: Failure = CODES[code]
      ? { text: CODES[code], signedOut: false }
      : failureOf(response.status, FAILED);
    return { failure };
  } catch {
    return { unknown: UNKNOWN };
  }
}

function request(kind: OfferKind, offer: Offer | null, content: NewPlan) {
  const client = browserClient();
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  // updated_at metin olarak aynen geri gider. Date'e çevrilseydi mikrosaniyesi kaybolurdu.
  const change = offer && { ...content, updated_at: offer.updated_at };
  if (kind === "plan") {
    if (!change) return client.POST("/v1/admin/billing/plans", { body: content, signal });
    const path = { plan_id: offer.id };
    return client.PUT("/v1/admin/billing/plans/{plan_id}", {
      params: { path },
      body: change,
      signal,
    });
  }
  if (!change) {
    return client.POST("/v1/admin/billing/credit-packs", {
      body: withoutFeatures(content),
      signal,
    });
  }
  return client.PUT("/v1/admin/billing/credit-packs/{pack_id}", {
    params: { path: { pack_id: offer.id } },
    body: withoutFeatures(change),
    signal,
  });
}

// JSON'a yazılırken undefined olan alan düşer, ek paketin ucu özellik görmez.
const withoutFeatures = <T extends NewPlan>(content: T) => ({ ...content, features: undefined });
