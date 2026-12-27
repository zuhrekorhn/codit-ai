// Girişe giden misafirin ya da kredisi yetmeyen üyenin yarım kalan mesajı. Yalnızca bu sekmede,
// sessionStorage'da durur. Misafirinki ancak sohbeti hesaba bağlanınca kendiliğinden gönderilir
// (sendTo). Üyeninki hiç kendiliğinden gönderilmez.
//
// Üye olan kişi e-postasındaki bağlantıyı yeni sekmede açar. Bu yüzden girişi başlatan mesajın bir
// kopyası localStorage'da da durur. Onu yalnızca o girişle dönen sekme alır (confirmDraft), alınca
// da siler. Başka hiçbir yol kopyayı okuyup ekrana yazmaz, bilgisayarı başkası da kullanıyor olabilir.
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
  // Kopyası var. Kopya alınmışsa mesajı başka sekme göndermiştir.
  isCopied?: boolean;
};

// "tab" bu sekmenin deposu, "browser" bütün sekmelerin ortak deposu.
const KEYS = { tab: "codit_draft", browser: "codit_draft_login" };
type Place = keyof typeof KEYS;
// Kayıt formu doldurulurken geçebilecek süre. Daha eski mesaj geri gelmez.
const ONE_HOUR = 60 * 60_000;

// forLogin: mesajın kimliği giriş adresiyle birlikte gidiyor.
export function saveDraft(id: string, text: string, { forLogin = false } = {}) {
  const draft = { id, text, expiresAt: Date.now() + ONE_HOUR };
  const isCopied = forLogin && write(draft, "browser");
  write({ ...draft, isCopied });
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

// Sohbet hesaba bağlandı. Yalnızca girişi başlatan mesaj gönderilebilir hale gelir. İki sekme de
// buraya gelirse kopyayı ilki alır, ikincisi mesajı bir daha göndermez.
export function confirmDraft(id: string, conversationId: string | null) {
  const copy = read("browser");
  const own = read();
  const draft = copy?.id === id ? copy : own?.id === id && !own.isCopied ? own : null;
  if (draft) write({ ...draft, sendTo: conversationId });
  else if (own?.id === id) remove();
  if (copy?.id === id) remove("browser");
}

// Ekrandaki sohbete ait mesaj. Kutuya yazılacaksa hemen, gönderilecekse cevap başlayınca silinir.
// Süresi dolan kopya da burada, yani her sohbet açılışında silinir (read).
export function takeDraft(conversationId: string | null) {
  const copy = read("browser");
  const draft = read();
  if (!draft) return null;
  if (draft.isCopied && copy?.id !== draft.id) {
    remove();
    return null;
  }
  if (draft.writeTo !== undefined) {
    return draft.writeTo === conversationId ? { ...draft, shouldSend: false } : null;
  }
  if (draft.sendTo === undefined) {
    remove();
    return { ...draft, shouldSend: false };
  }
  return draft.sendTo === conversationId ? { ...draft, shouldSend: true } : null;
}

export function clearDraft() {
  remove();
}

// Çıkan, sohbetini temizleyen ya da "Benim değil" diyen kişinin arkasında mesaj kalmaz.
export function forgetDrafts() {
  remove();
  remove("browser");
}

// Tarayıcı depolamaya izin vermiyorsa depoya dokunmak bile hata verir. Mesaj saklanamazsa giriş
// yine çalışır, kullanıcı onu yeniden yazar.
function storage(place: Place) {
  return place === "tab" ? sessionStorage : localStorage;
}

function write(draft: Draft, place: Place = "tab") {
  try {
    storage(place).setItem(KEYS[place], JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}

function read(place: Place = "tab"): Draft | null {
  try {
    const draft = JSON.parse(storage(place).getItem(KEYS[place]) ?? "null") as Draft | null;
    if (draft && draft.expiresAt > Date.now()) return draft;
  } catch {
    // Okunamayan kayıt da aşağıda silinir.
  }
  remove(place);
  return null;
}

function remove(place: Place = "tab") {
  try {
    storage(place).removeItem(KEYS[place]);
  } catch {
    // Silinecek bir şey de yok.
  }
}
