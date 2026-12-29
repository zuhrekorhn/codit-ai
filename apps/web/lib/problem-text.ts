// Hata kodlarının kullanıcıya gösterilen Türkçe karşılığı. Sunucu metin değil kod gönderir
// (contracts/openapi/README.md, 1. bölüm). Bilinmeyen kod genel bir metin alır.

// İçerik denetimine takılan isteğin ortak metni (#368). Kullanıcıya hangi konuya takıldığı bilerek
// söylenmiyor: konuyu söylemek metni yumuşatıp eşiği deneyerek atlatmayı kolaylaştırırdı. Kararın
// otomatik verildiğini söylüyoruz, çünkü denetimin var olduğunu hiç söylememek şeffaflık sorunu olurdu.
const BLOCKED = "İsteğini otomatik bir denetim durdurdu, mesajın gönderilmedi.";
const BLOCKED_AGAIN = "İsteği değiştirip yeniden deneyebilirsin.";

// Kendine zarar verme konusunda gösterilen yardım bilgisi. Cümle koşullu: roman için araştırma yapan
// biri yanlışlıkla engellenirse ona bir durum atfetmemeli, gerçekten zor durumdaki kişiye de ulaşmalı.
// ALO 183 Aile ve Sosyal Hizmetler Bakanlığı'nın hattı, 7 gün 24 saat çalışıyor ve yurt içinden ücretsiz
// (alo183.aile.gov.tr, son kontrol Aralık 2026). Türkiye'de yalnızca intihara ayrılmış ulusal bir hat yok;
// 182 hekim randevu hattı olduğu için onu yazmıyoruz.
export const HELP_LINE = "ALO 183 Sosyal Destek Hattı";
export const HELP_LINE_NUMBER = "183";
export const HELP_TEXT =
  "Bu konu seninle ya da bir yakınınla ilgiliyse 7 gün 24 saat ücretsiz arayabilirsin. Acil bir durum varsa 112'yi ara.";

// Soru kaydedilmedi. Yazılan metin kutuda durduğu için kullanıcı yeniden gönderebilir.
const REJECTED: Record<string, string> = {
  unreachable: "Sunucuya ulaşılamadı. Bağlantını kontrol edip yeniden gönder.",
  service_unavailable: "Şu an yoğunluk var. Biraz sonra yeniden gönder.",
  rate_limited: "Çok hızlı mesaj gönderdin. Biraz bekleyip yeniden dene.",
  answer_in_progress: "Bu sohbette başka bir cevap hazırlanıyor. O bitince yeniden gönder.",
  too_long: "Mesajın çok uzun. En fazla 100.000 karakter yazabilirsin.",
  context_too_long: "Mesajın bu model için çok uzun. Kısaltıp yeniden dene.",
  model_not_available: "Seçtiğin model artık kullanılamıyor. Mesaj kutusundan başka bir model seç.",
  model_cannot_see_images:
    "Seçtiğin model görselleri okuyamıyor. Mesaj kutusundan başka bir model seç.",
  image_not_available: "Eklediğin görsel artık kullanılamıyor. Kaldırıp yeniden ekle.",
  image_size_not_supported:
    "Görseli bu boyutta hazırlayamıyorum. Kenarları 16 ile 4096 piksel arasında olan, çok ince olmayan bir boyut yaz. Kredin düşmedi.",
  not_found: "Bu sohbet bulunamadı. Silinmiş olabilir.",
  unauthenticated: "Oturumun sona ermiş. Yeniden giriş yapman gerekiyor.",
  consent_required: "Devam etmeden önce metinleri onaylaman gerekiyor.",
  consent_unverified: "Onayların şu an doğrulanamadı. Biraz sonra yeniden gönder.",
  content_blocked: `${BLOCKED} ${BLOCKED_AGAIN} Kredin düşmedi.`,
  // Kriz anında "isteği değiştirip yeniden dene" demiyoruz. Yardım bilgisini bileşen ekliyor.
  content_blocked_self_harm: `${BLOCKED} Kredin düşmedi.`,
  moderation_unavailable:
    "Eklediğin görseli şu an denetleyemedim. Görseli kaldırıp mesajını gönderebilir ya da biraz sonra yeniden deneyebilirsin.",
};

// Misafirin gördüğü farklı metinler.
const GUEST_REJECTED: Record<string, string> = {
  trial_exhausted: "Bugünkü ücretsiz mesajını kullandın.",
  trial_closed: "Üye olmadan yazmak şu an kapalı.",
  membership_required: "Görsel oluşturmak için üye olman gerekiyor.",
  trial_session_claimed: "Bu sohbet bir hesaba eklenmiş. Devam etmek için giriş yapman gerekiyor.",
  turnstile_failed:
    "Bot denetimi tamamlanamadı. Reklam engelleyicin varsa bu sitede kapatıp yeniden gönder.",
  too_long: "Mesajın çok uzun. Kısaltıp yeniden gönder.",
  unauthenticated: "Oturumun sona ermiş. Sayfayı yenileyip yeniden gönder.",
  content_blocked: `${BLOCKED} ${BLOCKED_AGAIN} Ücretsiz hakkın düşmedi.`,
};

// Soru kaydedildi ama cevap tamamlanamadı.
const FAILED: Record<string, string> = {
  timeout: "Cevap çok uzun sürdüğü için yarıda kaldı.",
  answer_unreachable: "Cevaba ulaşılamadı. Bağlantını kontrol edip sayfayı yenile.",
  unauthenticated: "Oturumun sona ermiş. Yeniden giriş yapınca cevabı görebilirsin.",
};

// Görsel isteğinde farklı olan metinler.
const IMAGE_REJECTED: Record<string, string> = {
  too_long: "İsteğin çok uzun. Görsel için en fazla 4.000 karakter yazabilirsin.",
  model_not_available: "Görsel modeli şu an kullanılamıyor. Biraz sonra yeniden dene.",
  content_blocked: `Bu görseli oluşturamadım, isteğini otomatik bir denetim durdurdu. ${BLOCKED_AGAIN} Kredin düşmedi.`,
};

// limit: yöneticinin misafirin mesajına koyduğu sınır. Yalnızca mesaj uzunsa gelir.
export function rejectedText(code: string, isGuest = false, isImage = false, limit?: number) {
  if (isGuest && code === "too_long" && limit !== undefined) {
    return `Mesajın çok uzun. Üye olmadan en fazla ${limit.toLocaleString("tr-TR")} karakter yazabilirsin.`;
  }
  const text = (isGuest ? GUEST_REJECTED[code] : undefined) ?? (isImage && IMAGE_REJECTED[code]);
  return text || REJECTED[code] || "Mesajın gönderilemedi. Biraz sonra yeniden dene.";
}

// Eklenen görsel yüklenemedi. Mesaj, görsel kaldırılmadan gönderilmez.
const UPLOAD_FAILED: Record<string, string> = {
  unsupported_file_type: "Bu dosya eklenemiyor. JPEG, PNG ya da WebP bir görsel seç.",
  unreadable_image: "Bu görsel açılamadı. Dosya bozuk olabilir, başka bir görsel dene.",
  file_too_large: "Bu görsel çok büyük. Daha küçük bir görsel seç.",
  image_too_large: "Bu görsel çok büyük. Daha küçük bir görsel seç.",
  too_many_uploads: "Kısa sürede çok fazla görsel yükledin. Bir saat sonra yeniden dene.",
  // Mesaj yolundaki gibi hangi konuya takıldığını söylemiyoruz (#368). Burada "isteği değiştirip
  // yeniden dene" de demiyoruz, çünkü değiştirilecek bir metin yok, görselin kendisi duruyor.
  content_blocked: "Bu görseli ekleyemedim, otomatik bir denetim durdurdu. Başka bir görsel dene.",
  // Yardım bilgisini bileşen ekliyor.
  content_blocked_self_harm: "Bu görseli ekleyemedim, otomatik bir denetim durdurdu.",
  moderation_unavailable:
    "Görseli şu an denetleyemedim, bu yüzden ekleyemedim. Biraz sonra yeniden dene.",
};

export function uploadFailedText(code: string) {
  const isSameText = ["unauthenticated", "consent_required", "consent_unverified"].includes(code);
  if (isSameText) return rejectedText(code);
  return UPLOAD_FAILED[code] ?? "Görsel yüklenemedi. Kaldırıp yeniden ekleyebilirsin.";
}

// Görsel kaydedildi ama oluşturulamadı. Ayrılan kredi geri döner, kullanıcıdan bir şey düşmez.
// Sonucu bilinmeyen durumda kredi için bir şey söylenmez.
export function imageFailedText(code: string) {
  if (code in FAILED && code !== "timeout") return failedText(code);
  if (code === "rejected" || code === "content_blocked") {
    return IMAGE_REJECTED.content_blocked!;
  }
  return "Görsel oluşturulamadı. Kredin düşmedi.";
}

// Sohbetin adı değiştirilemedi ya da sohbet silinemedi.
export function changeFailedText(code: string) {
  const isKnown = code === "not_found" || code === "unauthenticated";
  return isKnown ? rejectedText(code) : "İşlem tamamlanamadı. Biraz sonra yeniden dene.";
}

export function modelFailedText(code: string) {
  const isKnown = code === "not_found" || code === "unauthenticated";
  return isKnown ? rejectedText(code) : "Model değiştirilemedi. Biraz sonra yeniden dene.";
}

export function searchFailedText(code: string) {
  const isKnown = code === "not_found" || code === "unauthenticated";
  return isKnown
    ? rejectedText(code)
    : "Web araması ayarı kaydedilemedi. Biraz sonra yeniden dene.";
}

export function ratingFailedText(code: string) {
  const isKnown = code === "not_found" || code === "unauthenticated";
  return isKnown ? rejectedText(code) : "Seçimin kaydedilemedi. Biraz sonra yeniden dene.";
}

export function reportFailedText(code: string) {
  const isKnown = code === "not_found" || code === "unauthenticated";
  return isKnown ? rejectedText(code) : "Şikâyetin gönderilemedi. Biraz sonra yeniden dene.";
}

// Yeniden üretme başarısız oldu ve önceki cevap ekranda kaldı.
export function regenerateFailedText(code: string, isModelPicked = false) {
  const isSameText = [
    "unauthenticated",
    "context_too_long",
    "model_not_available",
    "model_cannot_see_images",
    "rate_limited",
    "not_found",
    "consent_required",
    "consent_unverified",
    "content_blocked",
    "content_blocked_self_harm",
    "moderation_unavailable",
  ].includes(code);
  if (isSameText) return rejectedText(code);
  if (code === "answer_unreachable") return failedText(code);
  if (code === "cannot_regenerate" || code === "answer_in_progress") {
    return "Bu sohbet başka bir yerde devam etmiş. Sayfayı yenileyip yeniden dene.";
  }
  const text = "Yeni cevap tamamlanamadı, önceki cevabın duruyor.";
  return isModelPicked && MODEL_FAILED.includes(code) ? `${text} ${PICK_ANOTHER}` : text;
}

// Model cevap veremedi. Elle seçilen modelde yedeğe geçilmez, başka modeli kullanıcı seçer.
const MODEL_FAILED = ["provider_error", "timeout"];
const PICK_ANOTHER = "Mesaj kutusundan başka bir model seçip yeniden deneyebilirsin.";

// isModelPicked: hiç metin yazmadan hata veren modeli kullanıcı kendisi seçti.
export function failedText(code: string, isModelPicked = false) {
  if (isModelPicked && MODEL_FAILED.includes(code)) {
    return `Seçtiğin model cevap veremedi. ${PICK_ANOTHER}`;
  }
  return FAILED[code] ?? "Cevap tamamlanamadı. Sorunu biraz sonra yeniden sorabilirsin.";
}

// "Topla" isteği ya da çıkardığı özet başarısız oldu.
export function contextFailedText(code: string) {
  switch (code) {
    case "nothing_to_summarize":
      return "Toplanacak kadar eski mesaj yok.";
    case "rate_limited":
    case "unauthenticated":
    case "consent_required":
    case "not_found":
      return rejectedText(code);
    default:
      return "Düşünceler toplanamadı. Sohbet eskisi gibi devam ediyor, biraz sonra yeniden deneyebilirsin.";
  }
}
