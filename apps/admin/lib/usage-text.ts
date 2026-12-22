// Özetteki sayıları ekranda yazılacak hale çevirir. Tutarlar USD mikro-cent.
import type { UsageTotals } from "@codit/api-client";

import { MICRO_CENTS_PER_USD, usdText } from "./price-text";

const PERCENT = new Intl.NumberFormat("tr", { style: "percent", maximumFractionDigits: 1 });

// Tutarın iki haneli hali. Sıfır olmayan küçük tutar 0,00 görünmez.
export const shortUsdText = (microCents: number) => roundedUsdText(microCents, 2);

export function roundedUsdText(microCents: number, digits: number) {
  const amount = BigInt(microCents);
  const unit = unitOf(digits);
  if (amount > 0 && amount < unit) return `${unitsText(BigInt(1), digits)}'dan az`;
  return unitsText((amount + unit / BigInt(2)) / unit, digits);
}

// Bazı kayıtların tutarı öğrenilemediyse gerçek harcama yazandan yüksek olabilir.
type Spent = Pick<UsageTotals, "total_cost" | "unknown_cost_count">;

export function spentText({ total_cost: cost, unknown_cost_count: unknown }: Spent) {
  if (unknown === 0) return shortUsdText(cost);
  if (cost === 0) return "Bilinmiyor";
  return atLeastText(cost, 2);
}

// "En az" dediği için yukarı yuvarlamaz.
export function atLeastText(cost: number, digits: number) {
  const units = BigInt(cost) / unitOf(digits);
  return `En az ${units > 0 ? unitsText(units, digits) : usdText(twoDigits(cost))}`;
}

// 99.455 yerine 99.000: yazılan haneye sığmayan küçük tutarın ilk iki rakamı yeter.
function twoDigits(cost: number) {
  const unit = 10 ** Math.max(0, String(cost).length - 2);
  return Math.floor(cost / unit) * unit;
}

// Virgülden sonraki son hanenin değeri. İki hanede 1 senttir.
const unitOf = (digits: number) => MICRO_CENTS_PER_USD / BigInt(10 ** digits);

const unitsText = (units: bigint, digits: number) => {
  const scale = BigInt(10 ** digits);
  const whole = (units / scale).toLocaleString("tr-TR");
  return `${whole},${(units % scale).toString().padStart(digits, "0")}\u00a0$`;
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
