// Sistem promptunun yeni sürümünü kaydeder. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { type Failure, failureOf, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, sürüm kaydedilmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis bu metni kabul etmedi. Metin boş olmamalı ve token payını aşmamalı.",
  unknown: "Sonuç alınamadı, sürüm kaydedilmiş olabilir. Listeye bakıp yeniden dene.",
};

// Başarılıysa yeni sürümün adını döner.
export async function createPrompt(
  text: string,
  note: string,
): Promise<{ version: string } | Failure> {
  try {
    const { data, response } = await browserClient().POST("/v1/admin/system-prompts", {
      body: { text, note },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return { version: data.version };
    return failureOf(response.status, FAILED);
  } catch {
    return { text: FAILED.unknown, signedOut: false };
  }
}
