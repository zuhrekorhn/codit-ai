// Sistem promptunun yeni sürümünü kaydeder, sonucunu yazar ve yayına alır. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import type { Outcome } from "@/components/operation-dialog";

import { type Failure, failureIn, failureOf, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, sürüm kaydedilmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  422: "Servis bu metni kabul etmedi. Metin boş olmamalı, bölümler token payını aşmamalı.",
  unknown: "Sonuç alınamadı, sürüm kaydedilmiş olabilir. Listeye bakıp yeniden dene.",
};

export type NewPromptVersion = {
  text: string;
  searchText: string | null;
  imageText: string | null;
  note: string;
};

// Başarılıysa yeni sürümün adını döner.
export async function createPrompt(
  version: NewPromptVersion,
): Promise<{ version: string } | Failure> {
  try {
    const { data, response } = await browserClient().POST("/v1/admin/system-prompts", {
      body: {
        text: version.text,
        search_text: version.searchText,
        image_text: version.imageText,
        note: version.note,
      },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (data) return { version: data.version };
    return failureOf(response.status, FAILED);
  } catch {
    return { text: FAILED.unknown, signedOut: false };
  }
}

const PUBLISH_FAILED = {
  401: "Oturumun bitmiş, sürüm yayına alınmadı.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Sürüm bulunamadı.",
  409: "Bu sürüm zaten yayında. Sayfayı yenile.",
  422: "Önce soru setinin sonucunu yaz. Hiç yayına girmemiş sürüm sonucu olmadan yayına alınmaz.",
  // Aynı sürümü iki kez yayına almak zarar vermez, ikincisi "zaten yayında" der.
  unknown: "Sonuç alınamadı, sürüm yayına girmiş olabilir. Sayfayı yenileyip bak.",
};

// Başarılıysa null döner.
export function publishPrompt(version: string) {
  const request = browserClient().POST("/v1/admin/system-prompts/{version}/publish", {
    params: { path: { version } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, PUBLISH_FAILED);
}

const EVAL_FAILED = {
  401: "Oturumun bitmiş, sonuç kaydedilmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Sürüm bulunamadı.",
  409: "Bu sürüm bir kez yayına girdi, sonucu artık değişmez.",
  422: "Servis bu yazıyı kabul etmedi. Boş olmamalı ve 2.000 harfi geçmemeli.",
  unknown: "Yazı kaydedilmedi.",
};

// Aynı yazıyı yeniden kaydetmek zarar vermez.
const EVAL_UNKNOWN = "Sonuç alınamadı, yazı kaydedilmiş olabilir. Yeniden dene.";

export async function noteEval(version: string, evalNote: string): Promise<Outcome> {
  try {
    const { response } = await browserClient().PATCH("/v1/admin/system-prompts/{version}", {
      params: { path: { version } },
      body: { eval_note: evalNote },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.ok) return { done: "Soru setinin sonucu kaydedildi." };
    if (response.status >= 500) return { unknown: EVAL_UNKNOWN };
    return { failure: failureOf(response.status, EVAL_FAILED) };
  } catch {
    return { unknown: EVAL_UNKNOWN };
  }
}
