// İsteğin satırı açılınca görünen bilgiler.
import type { UsageRequest } from "@codit/api-client";

import { EFFORT_TEXT } from "./model-text";
import { usdText } from "./price-text";
import { tokenCountText } from "./token-count";

const SELECTED_BY: Record<string, string> = {
  auto: "Kurallar",
  manual: "Kullanıcı",
  trial: "Misafir kuralı",
};

export type Detail = { label: string; value: string };

export function detailsOf(request: UsageRequest, nameOf: (id: string) => string): Detail[] {
  const { selection_mode: mode, requested_model_id: requested } = request;
  const { fallback_from_model_id: first, reasoning_effort: effort } = request;
  const { estimated_cost: estimated, platform_cost: platform } = request;
  const { web_search_calls: searches, fallback_from_cost: firstCost } = request;
  const details = [
    // Yönetici denemesinde model seçilmez, denenen model bellidir.
    mode && { label: "Modeli seçen", value: SELECTED_BY[mode] ?? mode },
    requested &&
      requested !== request.model_id && {
        label: "Kullanıcının seçtiği model",
        value: nameOf(requested),
      },
    {
      label: "Yedeğe geçiş",
      value: first ? `${nameOf(first)} hata verdi, yedeğe geçildi` : "Olmadı",
    },
    { label: "Düşünme ayarı", value: effortText(effort) },
    { label: "Giriş token'ı", value: inputText(request) },
    { label: "Çıkış token'ı", value: outputText(request) },
    searches > 0 && {
      label: "Web araması",
      value: `${tokenCountText(searches)} arama, ${usdText(request.web_search_cost)}`,
    },
    { label: "Tam tutar", value: fullCostText(request) },
    estimated > 0 && { label: "Tahmini kısım", value: usdText(estimated) },
    firstCost > 0 && { label: "İlk modelin payı", value: usdText(firstCost) },
    platform > 0 && { label: "Kullanıcıdan alınmayan kısım", value: usdText(platform) },
  ];
  return details.filter((detail) => !!detail);
}

// Panelin tanımadığı yeni ayar olduğu gibi yazar.
function effortText(effort: string | null) {
  if (effort === null) return "Belirtilmedi ya da bilinmiyor";
  return (EFFORT_TEXT as Record<string, string>)[effort] ?? effort;
}

function inputText(request: UsageRequest) {
  const { input_tokens: count, cached_input_tokens: read, cache_write_tokens: written } = request;
  return countText(count, [
    !!read && `${tokenCountText(read)} önbellekten okundu`,
    !!written && `${tokenCountText(written)} önbelleğe yazıldı`,
  ]);
}

function outputText({ output_tokens: count, reasoning_tokens: thinking }: UsageRequest) {
  return countText(count, [
    thinking === null ? "düşünme payı bilinmiyor" : `${tokenCountText(thinking)} düşünme`,
  ]);
}

function countText(count: number | null, parts: (string | false)[]) {
  if (count === null) return "Bilinmiyor";
  const known = parts.filter(Boolean);
  return `${tokenCountText(count)}${known.length > 0 ? ` (${known.join(", ")})` : ""}`;
}

function fullCostText({ cost, cost_notes: notes }: UsageRequest) {
  if (!notes.includes("cost_unknown")) return usdText(cost);
  return cost === 0 ? "Bilinmiyor" : `En az ${usdText(cost)}`;
}
