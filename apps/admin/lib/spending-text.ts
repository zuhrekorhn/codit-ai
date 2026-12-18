// Denemenin tutarını ekranda yazılacak cümleye çevirir.
import type { TryResult } from "@codit/api-client";

import { usdText } from "./price-text";
import { tokenCountText } from "./token-count";

export function spendingText({ cost, usage }: Pick<TryResult, "cost" | "usage">) {
  // 0 ile null karışmamalı: null'da sağlayıcı ücret almış olabilir, ne kadar olduğu bilinmiyor.
  if (cost === null) return "Bu denemenin tutarı bilinmiyor, sağlayıcı ücret almış olabilir.";
  if (!usage) return "Bu deneme için ücret beklenmiyor.";
  const { input_tokens: input, output_tokens: output, reasoning_tokens: reasoning } = usage;
  return [
    `Bu deneme katalogdaki fiyata göre ${usdText(cost)} tuttu.`,
    `Giriş ${tokenCountText(input)}, çıkış ${tokenCountText(output)} token.`,
    reasoning === null
      ? "Sağlayıcı düşünme sayısını bildirmedi. Token sayılarını LiteLLM tahmin etmiş olabilir, gerçek tutar farklı çıkabilir."
      : `Çıkışın ${tokenCountText(reasoning)} token'ı düşünme.`,
    "Gerçek mesajlar daha uzun olduğu için genelde daha pahalıdır.",
  ].join(" ");
}
