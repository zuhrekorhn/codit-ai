// Özetteki sayıları ekranda yazılacak hale çevirir. Tutarlar USD mikro-cent.
import type { UsageTotals } from "@codit/api-client";

import { MICRO_CENTS_PER_USD, usdText } from "./price-text";

const CENT = MICRO_CENTS_PER_USD / BigInt(100);
const PERCENT = new Intl.NumberFormat("tr", { style: "percent", maximumFractionDigits: 1 });

// Tutarın iki haneli hali. Sıfır olmayan küçük tutar 0,00 görünmez.
export function shortUsdText(microCents: number) {
  const amount = BigInt(microCents);
  if (amount > 0 && amount < CENT) return "0,01\u00a0$'dan az";
  return centsText((amount + CENT / BigInt(2)) / CENT);
}

// Bazı kayıtların tutarı öğrenilemediyse gerçek harcama yazandan yüksek olabilir.
// "En az" dediği için yukarı yuvarlamaz.
export function spentText({ total_cost: cost, unknown_cost_count: unknown }: UsageTotals) {
  if (unknown === 0) return shortUsdText(cost);
  if (cost === 0) return "Bilinmiyor";
  const cents = BigInt(cost) / CENT;
  return `En az ${cents > 0 ? centsText(cents) : usdText(twoDigits(cost))}`;
}

// 99.455 yerine 99.000: bir sentten küçük tutarın ilk iki rakamı yeter.
function twoDigits(cost: number) {
  const unit = 10 ** Math.max(0, String(cost).length - 2);
  return Math.floor(cost / unit) * unit;
}

const centsText = (cents: bigint) => {
  const whole = (cents / BigInt(100)).toLocaleString("tr-TR");
  return `${whole},${(cents % BigInt(100)).toString().padStart(2, "0")}\u00a0$`;
};

export const shareText = (part: number, whole: number) =>
  whole === 0 ? "—" : PERCENT.format(part / whole);

// Yönetici denemeleri istek sayısında yok, bu yüzden tutarları da çıkarılır.
export function costPerRequest({ total_cost, admin_cost, request_count }: UsageTotals) {
  return request_count === 0 ? null : Math.round((total_cost - admin_cost) / request_count);
}

export function changeText(now: number, earlier: number) {
  if (now === earlier) return "değişmedi";
  // Sıfırdan artışın yüzdesi yok.
  if (earlier === 0) return "arttı";
  const change = PERCENT.format(Math.abs(now - earlier) / earlier);
  return `${change} ${now > earlier ? "arttı" : "azaldı"}`;
}

export const hasRecords = (totals: UsageTotals) => totals.request_count + totals.admin_count > 0;
