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
};

type Effort = AdminModel["reasoning_effort"];

// Seçenekler formda bu sırayla çıkar.
export const EFFORT_TEXT: Record<NonNullable<Effort>, string> = {
  none: "Düşünmesin",
  low: "Kısa",
  medium: "Orta",
};

export const NO_EFFORT = "Belirtilmedi";
// Yeni model formunda boş seçenek "Seç" demek, Belirtilmedi'nin orada kendi değeri var.
export const UNSET_EFFORT = "unset";

export const effortText = (effort: Effort) => (effort ? EFFORT_TEXT[effort] : NO_EFFORT);

// Sahte modeller infra/litellm/config.yaml'da fake- ile başlar. İstekleri dışarı çıkmaz, tutarları
// yalnızca denemek içindir.
export const isFake = ({ gateway_model_name: name }: Pick<AdminModel, "gateway_model_name">) =>
  name.startsWith("fake-");

export const KIND_TEXT: Record<AdminModel["kind"], string> = {
  text: "Metin",
  image: "Görsel",
  video: "Video",
};
