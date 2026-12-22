// Servisin sabit adlarının ekranda görünen karşılığı.
import type { AdminModel } from "@codit/api-client";

export const STATUS_TEXT: Record<AdminModel["status"], string> = {
  test: "Test",
  active: "Aktif",
  inactive: "Pasif",
};

export const PROVIDER_TEXT: Record<AdminModel["provider"], string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  google: "Google",
  deepseek: "DeepSeek",
  fal: "fal.ai",
  fake: "Sahte sağlayıcı",
};

type Effort = AdminModel["reasoning_effort"];

// Sağlayıcının kendi fiyat sayfası.
export const PRICE_PAGE: Partial<Record<AdminModel["provider"], string>> = {
  openai: "https://platform.openai.com/docs/pricing",
  anthropic: "https://platform.claude.com/docs/en/about-claude/pricing",
  google: "https://ai.google.dev/gemini-api/docs/pricing",
  deepseek: "https://api-docs.deepseek.com/quick_start/pricing",
};

// Seçenekler formda bu sırayla çıkar.
export const EFFORT_TEXT: Record<NonNullable<Effort>, string> = {
  none: "Düşünmesin",
  low: "Kısa",
  medium: "Orta",
};

export const NO_EFFORT = "Belirtilmedi";
// Yeni model formunda boş seçenek "Seç" demek, Belirtilmedi'nin orada kendi değeri var.
export const UNSET_EFFORT = "unset";

// Formdaki düşünme seçenekleri. accepted, modelin kabul ettikleri; bilinmiyorsa hepsi görünür.
// Kayıtlı ayar kabul edilmiyorsa da listede kalır, yoksa form onu sessizce değiştirirdi.
export function effortChoices(accepted: string[] | undefined, saved: Effort) {
  return (Object.keys(EFFORT_TEXT) as NonNullable<Effort>[])
    .map((effort) => ({ effort, isAccepted: accepted?.includes(effort) ?? true }))
    .filter(({ effort, isAccepted }) => isAccepted || effort === saved)
    .map(({ effort, isAccepted }) => ({
      effort,
      text: isAccepted ? EFFORT_TEXT[effort] : `${EFFORT_TEXT[effort]} (model kabul etmiyor)`,
    }));
}

export const effortText = (effort: Effort) => (effort ? EFFORT_TEXT[effort] : NO_EFFORT);

// Sahte modellerin istekleri dışarı çıkmaz, tutarları yalnızca denemek içindir.
export const isFake = ({ provider }: Pick<AdminModel, "provider">) => provider === "fake";

export const KIND_TEXT: Record<AdminModel["kind"], string> = {
  text: "Metin",
  image: "Görsel",
  video: "Video",
};
