// Şikâyeti bakıldı diye işaretler. Tarayıcıda çalışır.
import { browserClient } from "@codit/api-client/browser";

import { failureIn, TIMEOUT_MS } from "./failure";

const FAILED = {
  401: "Oturumun bitmiş, şikâyet işaretlenmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Bu şikâyet artık yok, sohbeti silinmiş.",
  unknown: "Sonuç alınamadı. Yeniden basman bir şey bozmaz.",
};

// Başarılıysa null döner.
export function reviewReport(messageId: string) {
  const request = browserClient().PUT("/v1/admin/chat/reports/{message_id}/review", {
    params: { path: { message_id: messageId } },
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  return failureIn(request, FAILED);
}
