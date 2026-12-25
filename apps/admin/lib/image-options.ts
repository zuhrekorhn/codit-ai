// Görsel modelinin boyut tablosu: her oran ve kalite için sağlayıcıya giden boyut ve görselin token'ı.
// Servis görselin tutarını bu tablodan hesaplar, açık modelde her satır ölçülmüş olmalıdır.
import type { AdminModel, PriceAmounts } from "@codit/api-client";

import { tokenCount } from "./token-count";

export type ImageOption = AdminModel["image_options"][number];
export type Aspect = ImageOption["aspect"];
export type Quality = ImageOption["quality"];

// Sözleşmedeki sırayla. Servis satırları da bu sırayla döner.
export const ASPECTS: Aspect[] = ["square", "landscape", "portrait", "wide", "tall"];
// Her model bu oranları üretemez. Satırı bütünüyle boş bırakılırsa gönderilmez.
const OPTIONAL: Aspect[] = ["wide", "tall"];
export const isOptional = (aspect: Aspect) => OPTIONAL.includes(aspect);
export const QUALITIES: Quality[] = ["low", "medium"];

export const ASPECT_TEXT: Record<Aspect, string> = {
  square: "Kare",
  landscape: "Yatay",
  portrait: "Dikey",
  wide: "Geniş",
  tall: "Uzun",
};
export const QUALITY_TEXT: Record<Quality, string> = { low: "Düşük", medium: "Orta" };

export const MAX_SIDE = 8192; // servisin sınırı

export type OptionKey = Pick<ImageOption, "aspect" | "quality">;
type Part = "width" | "height" | "expected_output_tokens" | "measured";
export type OptionFieldName = `${Aspect}.${Quality}.${Part}`;
export type OptionErrors = Partial<Record<OptionFieldName, string>>;

// Satırın ekrandaki adı, örneğin "Kare, düşük kalite".
export const optionText = ({ aspect, quality }: OptionKey) =>
  `${ASPECT_TEXT[aspect]}, ${QUALITY_TEXT[quality].toLowerCase()} kalite`;

export const fieldName = (aspect: Aspect, quality: Quality, part: Part): OptionFieldName =>
  `${aspect}.${quality}.${part}`;

// Formdaki her satır sözleşmedeki sırayla.
export const KEYS = ASPECTS.flatMap((aspect) => QUALITIES.map((quality) => ({ aspect, quality })));

// Formda baştan yazılacak değer. Bilinmeyen alan boş kalır.
export type Draft = {
  aspect: Aspect;
  quality: Quality;
  width?: number;
  height?: number;
  expected_output_tokens?: number;
  measured: boolean;
};

// gpt-image-2.6-flare ile ölçülen görsel token'ları. İlk üçü #350'de, sonraki üçü #640'ta,
// geniş ve uzun olanlar #902'de ölçüldü.
const FLARE = "gpt-image-2.6-flare";
const FLARE_SIZES: Record<Aspect, [number, number]> = {
  square: [1024, 1024],
  landscape: [1536, 1024],
  portrait: [1024, 1536],
  wide: [1536, 512],
  tall: [512, 1536],
};
const FLARE_TOKENS: Partial<Record<`${Aspect}.${Quality}`, number>> = {
  "square.low": 824,
  "square.medium": 1449,
  "landscape.medium": 1132,
  "landscape.low": 664,
  "portrait.low": 664,
  "portrait.medium": 1132,
  "wide.low": 236,
  "wide.medium": 443,
  "tall.low": 236,
  "tall.medium": 443,
};

const isFlare = (model: AdminModel) =>
  model.gateway_model_name === FLARE || model.gateway_model_name.endsWith(`/${FLARE}`);

// Tablo kayıtlıysa onu, değilse gpt-image-2.6-flare'de ölçülen değerleri, başka modelde boşluğu verir.
export function startingRows(model: AdminModel): Draft[] {
  return KEYS.map(({ aspect, quality }) => {
    const saved = model.image_options.find(
      (row) => row.aspect === aspect && row.quality === quality,
    );
    if (saved)
      return { ...saved, expected_output_tokens: saved.expected_output_tokens ?? undefined };
    if (!isFlare(model)) return { aspect, quality, measured: false };
    const [width, height] = FLARE_SIZES[aspect];
    const tokens = FLARE_TOKENS[`${aspect}.${quality}`];
    return { aspect, quality, width, height, expected_output_tokens: tokens, measured: !!tokens };
  });
}

const SIDE_ERROR = `1 ile ${MAX_SIDE.toLocaleString("tr")} arasında tam sayı yaz.`;
const FIT_ERROR: Record<Aspect, string> = {
  square: "Karede genişlik ve yükseklik eşit olmalı.",
  landscape: "Yatayda genişlik yükseklikten büyük olmalı.",
  portrait: "Dikeyde yükseklik genişlikten büyük olmalı.",
  wide: "Genişte genişlik, yüksekliğin en az iki katı olmalı.",
  tall: "Uzunda yükseklik, genişliğin en az iki katı olmalı.",
};
export const UNMEASURED_IN_ACTIVE =
  "Model açık, bu satırı gerçek modelle ölçmeden kaydedemezsin. Önce modeli kapat ya da ölç.";

// errors doluysa value eksiktir ve gönderilmez. Yalnızca LiteLLM'deki (token fiyatlı) model için.
export function readImageOptions(form: FormData, model: AdminModel) {
  const errors: OptionErrors = {};
  const isEmpty = ({ aspect, quality }: OptionKey) =>
    isOptional(aspect) &&
    (["width", "height", "expected_output_tokens"] as const).every(
      (part) => String(form.get(fieldName(aspect, quality, part)) ?? "").trim() === "",
    );
  const value = KEYS.filter((key) => !isEmpty(key)).map(({ aspect, quality }) => {
    const name = (part: Part) => fieldName(aspect, quality, part);
    const width = side(form.get(name("width")));
    const height = side(form.get(name("height")));
    const tokens = tokenCount(form.get(name("expected_output_tokens")));
    const measured = form.get(name("measured")) === "on";
    if (width === undefined) errors[name("width")] = SIDE_ERROR;
    if (height === undefined) errors[name("height")] = SIDE_ERROR;
    else if (width !== undefined && !fits(aspect, width, height)) {
      errors[name("height")] = FIT_ERROR[aspect];
    }
    if (tokens === undefined)
      errors[name("expected_output_tokens")] = "Tam sayı yaz, örneğin 1.056.";
    if (!measured && model.status === "active") errors[name("measured")] = UNMEASURED_IN_ACTIVE;
    return {
      aspect,
      quality,
      width,
      height,
      expected_output_tokens: tokens ?? null,
      measured,
    } as ImageOption;
  });
  return { value, errors };
}

function side(value: FormDataEntryValue | null) {
  const text = String(value ?? "").trim();
  if (!/^\d+$/.test(text)) return undefined;
  const count = Number(text);
  return count >= 1 && count <= MAX_SIDE ? count : undefined;
}

function fits(aspect: Aspect, width: number, height: number) {
  const fitting: Record<Aspect, boolean> = {
    square: width === height,
    landscape: width > height,
    portrait: width < height,
    wide: width >= height * 2,
    tall: height >= width * 2,
  };
  return fitting[aspect];
}

// Görselin çıkış ücreti, USD mikro-cent. Tarifin (giriş) ücreti eklenmez, o birkaç yüz token tutar.
// Servisteki gibi tek seferde yukarı yuvarlanır.
export function imageCost(option: ImageOption, price: PriceAmounts) {
  const tokens = option.expected_output_tokens;
  if (tokens === null || price.output_per_mtok === null) return null;
  const million = BigInt(1_000_000);
  const cost = (BigInt(tokens) * BigInt(price.output_per_mtok) + million - BigInt(1)) / million;
  return Number(cost);
}
