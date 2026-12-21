// Görsel modelinin boyut tablosu: her oran ve kalite için sağlayıcıya giden boyut ve görselin token'ı.
// Servis görselin tutarını bu tablodan hesaplar, açık modelde her satır ölçülmüş olmalıdır.
import type { AdminModel, PriceAmounts } from "@codit/api-client";

export type ImageOption = AdminModel["image_options"][number];
export type Aspect = ImageOption["aspect"];
export type Quality = ImageOption["quality"];

export const ASPECT_TEXT: Record<Aspect, string> = {
  square: "Kare",
  landscape: "Yatay",
  portrait: "Dikey",
};
export const QUALITY_TEXT: Record<Quality, string> = { low: "Düşük", medium: "Orta" };

export type OptionKey = Pick<ImageOption, "aspect" | "quality">;

// Satırın ekrandaki adı, örneğin "Kare, düşük kalite".
export const optionText = ({ aspect, quality }: OptionKey) =>
  `${ASPECT_TEXT[aspect]}, ${QUALITY_TEXT[quality].toLowerCase()} kalite`;

// Görselin çıkış ücreti, USD mikro-cent. Tarifin (giriş) ücreti eklenmez, o birkaç yüz token tutar.
// Servisteki gibi tek seferde yukarı yuvarlanır.
export function imageCost(option: ImageOption, price: PriceAmounts) {
  const tokens = option.expected_output_tokens;
  if (tokens === null || price.output_per_mtok === null) return null;
  const million = BigInt(1_000_000);
  const cost = (BigInt(tokens) * BigInt(price.output_per_mtok) + million - BigInt(1)) / million;
  return Number(cost);
}
