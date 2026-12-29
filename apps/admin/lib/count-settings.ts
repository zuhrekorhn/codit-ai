// Tek sayılık ayarları okur ve değiştirir. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import type { Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, sınır değişmedi. Yeni sekmede giriş yap, sonra burada yeniden dene.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  unknown: "Servis bu değeri kabul etmedi.",
};
const UNKNOWN =
  "Sonuç alınamadı, sınır değişmiş olabilir. Tekrar dene ya da kapatıp sayfadaki değere bak.";

const signal = () => AbortSignal.timeout(TIMEOUT_MS);

export const readGuestLimit = () =>
  valueOf(
    browserClient().GET("/v1/admin/chat/limits", { signal: signal() }),
    (limits) => limits.guest_max_characters,
  );

export const saveGuestLimit = (count: number) =>
  outcomeOf(
    browserClient().PUT("/v1/admin/chat/limits", {
      body: { guest_max_characters: count },
      signal: signal(),
    }),
  );

export const readUploadLimit = () =>
  valueOf(
    browserClient().GET("/v1/admin/media-jobs/upload-settings", { signal: signal() }),
    (settings) => settings.images_per_hour,
  );

export const saveUploadLimit = (count: number) =>
  outcomeOf(
    browserClient().PUT("/v1/admin/media-jobs/upload-settings", {
      body: { images_per_hour: count },
      signal: signal(),
    }),
  );

// Okunamazsa null.
async function valueOf<T>(
  request: Promise<{ data?: T | undefined }>,
  pick: (data: T) => number,
): Promise<number | null> {
  try {
    const { data } = await request;
    return data === undefined ? null : pick(data);
  } catch {
    return null;
  }
}

async function outcomeOf(request: Promise<{ response: Response }>): Promise<Outcome> {
  try {
    const { response } = await request;
    if (response.ok) return { done: "Sınır değişti ve hemen geçerli oldu." };
    if (response.status >= 500) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, FAILED) };
  } catch {
    return { unknown: UNKNOWN };
  }
}
