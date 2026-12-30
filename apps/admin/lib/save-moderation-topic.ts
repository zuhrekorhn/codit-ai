// Denetim konusunu açar, kapatır ya da hassasiyetini değiştirir. Tarayıcıda çalışır.
import type { ModerationTopic } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { Outcome } from "@/components/operation-dialog";

import { failureOf, TIMEOUT_MS } from "./failure";
import { LEVEL_TEXT } from "./moderation-text";

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş, ayar değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu konu bulunamadı, sayfayı yenile.",
  422: "Servis bu değişikliği kabul etmedi. Sayfayı yenileyip yeniden dene.",
};
const UNKNOWN = "Sonuç alınamadı, ayar değişmiş olabilir. Tekrar denemek zarar vermez.";

export type SelectableLevel = Exclude<ModerationTopic["level"], "fixed">;
// Yalnızca değişen alan gider. İkisi birden gitseydi başka bir yöneticinin o arada yaptığı
// değişiklik ezilirdi.
export type TopicChange = { is_enabled: boolean } | { level: SelectableLevel };

export async function saveModerationTopic(
  { channel, topic }: Pick<ModerationTopic, "channel" | "topic">,
  change: TopicChange,
): Promise<Outcome> {
  try {
    const { data, response } = await browserClient().PATCH(
      "/v1/admin/moderation-topics/{channel}/{topic}",
      {
        params: { path: { channel, topic } },
        body: change,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (data) return { done: doneText(change) };
    if (!(response.status in FAILED)) return { unknown: UNKNOWN };
    return { failure: failureOf(response.status, { ...FAILED, unknown: UNKNOWN }) };
  } catch {
    return { unknown: UNKNOWN };
  }
}

function doneText(change: TopicChange) {
  if ("level" in change) return `Hassasiyet: ${LEVEL_TEXT[change.level]}.`;
  return change.is_enabled ? "Konu açıldı." : "Konu kapatıldı.";
}
