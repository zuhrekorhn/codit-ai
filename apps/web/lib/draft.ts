// Girişe giden misafirin ya da kredisi yetmeyen üyenin yarım kalan mesajı. Yalnızca bu sekmede,
// sessionStorage'da durur. Misafirinki ancak sohbeti hesaba bağlanınca kendiliğinden gönderilir
// (sendTo). Üyeninki hiç kendiliğinden gönderilmez.
import type { ImageOptions } from "@codit/api-client";

type Draft = {
  // Girişle birlikte giden kimlik. Mesaj gönderilirken Idempotency-Key de budur, bu yüzden sayfa
  // yenilense bile ikinci bir cevap üretilmez.
  id: string;
  text: string;
  // Mesaj bir görsel isteğiyse ayarları. Kutuya geri gelince görsel modu da bu ayarla açılır.
  image?: ImageOptions;
  // Mesaja eklenmiş, yüklenmiş görseller.
  fileIds?: string[];
  expiresAt: number;
  // Gönderileceği sohbet, null ise yeni sohbet. Alan yoksa mesaj yalnızca kutuya yazılır.
  sendTo?: string | null;
  // Yazılacağı sohbet, null ise yeni sohbet. Alan yoksa ilk açılan sohbetin kutusuna yazılır.
  writeTo?: string | null;
};

const KEY = "codit_draft";
// Kayıt formu doldurulurken geçebilecek süre. Daha eski mesaj geri gelmez.
const ONE_HOUR = 60 * 60_000;

export function saveDraft(id: string, text: string) {
  write({ id, text, expiresAt: Date.now() + ONE_HOUR });
}

// Geri dönen mesaj sayfa yenilenince de kutuda durur. Gönderilince ya da kutu boşaltılınca silinir.
export function keepDraft(
  id: string,
  text: string,
  conversationId: string | null,
  { image, fileIds = [] }: Pick<Draft, "image" | "fileIds"> = {},
) {
  write({
    id,
    text,
    ...(image ? { image } : {}),
    ...(fileIds.length > 0 ? { fileIds } : {}),
    expiresAt: Date.now() + ONE_HOUR,
    writeTo: conversationId,
  });
}

// Sohbet hesaba bağlandı. Yalnızca girişi başlatan mesaj gönderilebilir hale gelir.
export function confirmDraft(id: string, conversationId: string | null) {
  const draft = read();
  if (draft?.id === id) write({ ...draft, sendTo: conversationId });
}

// Ekrandaki sohbete ait mesaj. Kutuya yazılacaksa hemen, gönderilecekse cevap başlayınca silinir.
export function takeDraft(conversationId: string | null) {
  const draft = read();
  if (!draft) return null;
  if (draft.writeTo !== undefined) {
    return draft.writeTo === conversationId ? { ...draft, shouldSend: false } : null;
  }
  if (draft.sendTo === undefined) {
    clearDraft();
    return { ...draft, shouldSend: false };
  }
  return draft.sendTo === conversationId ? { ...draft, shouldSend: true } : null;
}

export function clearDraft() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // Tarayıcı depolamaya izin vermiyorsa silinecek bir şey de yok.
  }
}

function write(draft: Draft) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(draft));
  } catch {
    // Mesaj saklanamazsa giriş yine çalışır, kullanıcı onu yeniden yazar.
  }
}

function read(): Draft | null {
  try {
    const draft = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Draft | null;
    return draft && draft.expiresAt > Date.now() ? draft : null;
  } catch {
    return null;
  }
}
