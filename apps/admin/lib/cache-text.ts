// Önbellek sayılarının ekrandaki hali.
import type { UsageTotals } from "@codit/api-client";

import { shareText, shortUsdText } from "./usage-text";

type CacheTokens = Pick<UsageTotals, "cached_input_tokens" | "cacheable_input_tokens">;

export const cacheShareText = (tokens: CacheTokens) =>
  shareText(tokens.cached_input_tokens, tokens.cacheable_input_tokens);

// Eksi kazanç, önbelleğe yazmanın ek maliyetidir. Tutar eksi işaretiyle değil sözle yazılır.
export const savingText = (saving: number) =>
  saving < 0 ? `${shortUsdText(-saving)} ek maliyet` : shortUsdText(saving);
