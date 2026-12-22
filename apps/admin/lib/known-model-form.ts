// Bilinen modelin bilgilerinden formun ilk değerlerini çıkarır. Tarayıcıda da çalışır.
import type { AdminModel, KnownModel } from "@codit/api-client";

import { istanbulDay } from "./date-range";

// Kredi mesajdan önce en uzun cevaba göre ayrılıyor. Sağlayıcının sınırı (ör. 128.000) yazılsaydı
// her mesaj gereksiz çok kredi ayırırdı (services/model/README.md).
const MAX_OUTPUT = 16_000;
const MAX_WINDOW = 280_000;
// Pencere zam sınırını en çok bu kadar geçer. Cevabın payı çıkınca giriş zammın altında kalır.
const OVER_LONG_LIMIT = MAX_OUTPUT / 2;

export type StartingValues = {
  display_name: string;
  context_window: number | null;
  max_output_tokens: number | null;
};

export const bareName = (name: string) => name.slice(name.lastIndexOf("/") + 1);

// "Claude Opus 5.6", "claude-opus-5-6" ve "anthropic/claude-opus-5-6" aynı modeldir.
const sameName = (name: string) =>
  bareName(name.trim())
    .toLowerCase()
    .replace(/[\s._]+/g, "-");

export function findKnown(name: string, known: KnownModel[]) {
  const wanted = sameName(name);
  return known.find((model) => sameName(model.gateway_model_name) === wanted) ?? null;
}

// Katalogdaki modelin kabul ettiği düşünme ayarları. Model listede yoksa bilinmez.
export const acceptedEfforts = (
  model: Pick<AdminModel, "gateway_model_name" | "provider">,
  known: KnownModel[] | null,
) =>
  findKnown(
    model.gateway_model_name,
    (known ?? []).filter(({ provider }) => provider === model.provider),
  )?.reasoning_efforts;

// Yazılan metin adın herhangi bir yerinde geçebilir.
export function matching(text: string, models: KnownModel[]) {
  const wanted = sameName(text);
  return models.filter(({ gateway_model_name: name }) => sameName(name).includes(wanted));
}

// Sağlayıcının kapattığı model artık cevap vermez.
export const isClosed = ({ closes_at: day }: KnownModel) =>
  day !== null && day <= istanbulDay(new Date());

// Kapanmasına üç aydan az kalan modelin tarihi listede de yazar.
const CLOSING_SOON_MS = 90 * 24 * 60 * 60 * 1000;

export const closesSoon = ({ closes_at: day }: KnownModel) =>
  day !== null && day <= istanbulDay(new Date(Date.now() + CLOSING_SOON_MS));

// Sürümün çıkış tarihi: "gpt-4o-2024-08-06", "claude-haiku-4-5-20251001" ya da "gpt-4-0613".
const RELEASE_DATE = /-(\d{4}-\d{2}-\d{2}|\d{8}|\d{4})$/;

// Aynı modelin tarihli kopyaları listeyi uzatır. Tarihsiz adı seçilemiyorsa kopya listede kalır.
function withoutDatedCopies(models: KnownModel[]) {
  const usable = new Map(models.map((model) => [model.gateway_model_name, model.is_available]));
  return models.filter(({ gateway_model_name: name, is_available }) => {
    const original = usable.get(name.replace(RELEASE_DATE, ""));
    return !RELEASE_DATE.test(name) || original === undefined || (is_available && !original);
  });
}

// Listede önerilenler. Hesabımızın kullanabildikleri, metin modelleri ve yeni
// sürümler önce gelir.
export const suggestedModels = (known: KnownModel[], provider: string) =>
  withoutDatedCopies(known.filter((model) => model.is_supported && !isClosed(model)))
    .filter((model) => !model.catalog_model_id && (provider === "" || model.provider === provider))
    .sort(
      (a, b) =>
        Number(b.is_available) - Number(a.is_available) ||
        Number(a.kind === "image") - Number(b.kind === "image") ||
        b.gateway_model_name.localeCompare(a.gateway_model_name, "en", { numeric: true }),
    );

// Kayıtlarda kullanılan sabit ad, modelin adından. En çok 64 karakter olabilir, sona eklenecek
// numaraya da yer kalır (lib/save-model.ts).
export const codeOf = (name: string) =>
  bareName(name.trim())
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .slice(0, 60)
    .replace(/^-|-$/g, "");

export function startingValues(model: KnownModel): StartingValues {
  const bare = bareName(model.gateway_model_name);
  const limitOf = (own: number, upper: number | null) => (upper ? Math.min(own, upper) : null);
  const longAbove = model.price?.long_above_tokens;
  const window = longAbove ? Math.min(MAX_WINDOW, longAbove + OVER_LONG_LIMIT) : MAX_WINDOW;
  return {
    display_name: displayName(bare),
    context_window: limitOf(window, model.max_input_tokens),
    max_output_tokens: limitOf(MAX_OUTPUT, model.max_output_tokens),
  };
}

const BRANDS: Record<string, string> = { gpt: "GPT", deepseek: "DeepSeek" };

// "gpt-6.2-sol" için "GPT-6.2 Sol", "claude-opus-5-6" için "Claude Opus 5.6".
export function displayName(bare: string) {
  return bare
    .replace(/(?<=-\d{1,2})-(?=\d{1,2}(-|$))/g, ".")
    .split("-")
    .map((word) => BRANDS[word] ?? word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
    .replace(/^GPT (?=\d)/, "GPT-");
}
