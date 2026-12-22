// Model bilgilerinin ekrandaki adları. Formlar, modelin sayfası ve işlem geçmişi buradan okur.
// hint formda alanın altında yazar. Alanların adı sözleşmedekiyle aynıdır.
import type { AdminModel } from "@codit/api-client";

export const FIELD_TEXT = {
  display_name: {
    label: "Kullanıcının göreceği ad",
    hint: "Sitede model seçerken bu ad çıkar.",
  },
  code: {
    label: "Sistemdeki sabit adı",
    hint: "Kayıtlarda kullanılır, sonradan değişmez. Örneğin gpt-6-sol.",
  },
  provider: { label: "Sağlayıcı", hint: "Modeli sunan firma." },
  gateway_model_name: {
    label: "Sağlayıcıdaki model adı",
    hint: "Başına sağlayıcının adını ekle. Örneğin openai/gpt-6-sol. Model açıldıktan sonra değişmez.",
  },
  context_window: {
    label: "Bağlam penceresi",
    hint: "Tek seferde işleyebileceği metin. Sohbet ve cevabın toplamı.",
  },
  max_output_tokens: {
    label: "Cevabın en fazla uzunluğu",
    hint: "Model bundan uzun cevap yazamaz.",
  },
  reasoning_effort: {
    label: "Düşünme ayarı",
    hint: "Modelin cevaptan önce ne kadar düşüneceği. Belirtilmedi seçilirse firmanın varsayılanı kullanılır.",
  },
  input_per_mtok: {
    label: "Okuma ücreti (giriş)",
    hint: "Modelin okuduğu metin için sağlayıcıya ödediğimiz tutar.",
  },
  output_per_mtok: {
    label: "Yazma ücreti (çıkış)",
    hint: "Modelin yazdığı cevap için sağlayıcıya ödediğimiz tutar.",
  },
  cache_read_per_mtok: {
    label: "Önbellekten okuma",
    hint: "Tekrar gönderilen metnin indirimli fiyatı. Yoksa boş bırak.",
  },
  cache_write_per_mtok: {
    label: "Önbelleğe yazma",
    hint: "Metni ilk kez hatırlatmanın fiyatı. Yoksa boş bırak.",
  },
  web_search_per_call: {
    label: "İnternette arama",
    hint: "Bir aramanın dolar tutarı, token başına değil. Örneğin OpenAI'da 0,01. Yoksa boş bırak, o zaman model arama yapamaz.",
  },
  long_above_tokens: {
    label: "Uzun giriş sınırı",
    hint: "Modele giden metin bu uzunluğu geçince zam başlar. Örneğin OpenAI'da 272.000.",
  },
  long_input_per_mtok: {
    label: "Zamlı okuma ücreti",
    hint: "Sınır geçilince okunan metnin tamamı için ödediğimiz tutar.",
  },
  long_output_per_mtok: {
    label: "Zamlı yazma ücreti",
    hint: "Sınır geçilince yazılan cevap için ödediğimiz tutar.",
  },
  long_cache_read_per_mtok: {
    label: "Zamlı önbellekten okuma",
    hint: "Sınır geçilince önbellekten okumanın fiyatı. Yoksa boş bırak.",
  },
  long_cache_write_per_mtok: {
    label: "Zamlı önbelleğe yazma",
    hint: "Sınır geçilince önbelleğe yazmanın fiyatı. Yoksa boş bırak.",
  },
};

export const LONG_INPUT_TEXT = {
  label: "Uzun girişte fiyat artıyor",
  hint: "Bazı sağlayıcılar çok uzun sohbette isteğin tamamını zamlı fiyattan ücretler. Fiyat sayfasında böyle bir zam yoksa işaretleme.",
};

// Bilinen modeller okunabildiyse adın altında bu yazar.
export const KNOWN_NAME_HINT =
  "Adı yaz ya da listeden seç, örneğin claude-opus-5-6. Tanınan modelin bilgileri kendiliğinden dolar.";

export const SIZES_FIRST =
  "Ekledikten sonra modelin sayfasında boyut tablosunu doldur, tablo dolmadan model açılmaz.";

export const PRICE_PAGES: Partial<Record<AdminModel["provider"], string>> = {
  openai: "https://developers.openai.com/api/docs/pricing",
  anthropic: "https://platform.claude.com/docs/en/about-claude/pricing",
  google: "https://ai.google.dev/gemini-api/docs/pricing",
  deepseek: "https://api-docs.deepseek.com/quick_start/pricing",
};

export const TOKEN_PRICE_NOTE =
  "Sağlayıcıya 1 milyon token için ödediğimiz dolar. Kullanıcıdan alınan ücret değildir.";

// Görsel modelinde alanların adı aynı, açıklaması farklı.
export const IMAGE_FIELD_HINT = {
  gateway_model_name:
    "Başına sağlayıcının adını ekle. Örneğin openai/gpt-image-2.6-flare. Model açıldıktan sonra değişmez.",
  input_per_mtok: "Kullanıcının yazdığı tarif için sağlayıcıya ödediğimiz tutar.",
  output_per_mtok: "Modelin çizdiği görsel için sağlayıcıya ödediğimiz tutar.",
};

export const IMAGE_PRICE_NOTE = `${TOKEN_PRICE_NOTE} OpenAI görseli de token'la ücretlendirir. Görselde önbellek ve uzun giriş fiyatı yoktur.`;
