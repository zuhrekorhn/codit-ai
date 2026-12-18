// Düzenleme formu ayarı kaydetmeden önce modeli dener. Kaydedince model sayfasına geçilir ve
// denemenin sonucu orada gösterilir. Sonuç yalnızca bu sekmenin belleğinde, bir kez okunana kadar durur.
import type { Tried } from "./try-model";

const tries = new Map<string, Tried>();

export const keepTry = (modelId: string, tried: Tried) => void tries.set(modelId, tried);
export const savedTry = (modelId: string) => tries.get(modelId) ?? null;
export const forgetTry = (modelId: string) => void tries.delete(modelId);
