// Denemenin tutarını ekranda yazılacak cümleye çevirir.
import type { TryResult } from "@codit/api-client";

import { usdText } from "./price-text";
import { tokenCountText } from "./token-count";

export function spendingText({ cost, usage }: Pick<TryResult, "cost" | "usage">, isImage = false) {
  // 0 ile null karışmamalı: null'da sağlayıcı ücret almış olabilir, ne kadar olduğu bilinmiyor.
  if (cost === null) return "Bu denemenin tutarı bilinmiyor, sağlayıcı ücret almış olabilir.";
  if (!usage) return "Bu deneme için ücret beklenmiyor.";
  const { input_tokens: input, output_tokens: output, reasoning_tokens: reasoning } = usage;
  const fromCatalog = usage.estimated_from_catalog;
  const guessed = usage.counted_by_gateway || fromCatalog;
  return [
    `Bu deneme katalogdaki fiyata göre ${guessed ? "tahminen " : ""}${usdText(cost)} tuttu.`,
    `Giriş ${tokenCountText(input)}, çıkış ${tokenCountText(output)} token.`,
    usage.web_search_calls > 0 && `İnternette ${usage.web_search_calls} arama yaptı.`,
    fromCatalog
      ? "Sağlayıcı token sayısını göndermedi, sayılar boyut tablosundan geldi."
      : !isImage && thinkingText(guessed, reasoning),
    isImage
      ? "Kullanıcının tarifi daha uzun olduğu için gerçek görsel biraz daha pahalıdır."
      : "Gerçek mesajlar daha uzun olduğu için genelde daha pahalıdır.",
  ]
    .filter(Boolean)
    .join(" ");
}

function thinkingText(guessed: boolean, reasoning: number | null) {
  if (guessed) {
    return "Sağlayıcı token sayısını göndermedi, sayıları LiteLLM tahmin etti. Düşünme bu sayılarda yok, gerçek tutar daha yüksek olabilir.";
  }
  if (reasoning === null) return "Sağlayıcı düşünme sayısını bildirmedi.";
  return `Çıkışın ${tokenCountText(reasoning)} token'ı düşünme.`;
}
