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

export const effortText = (effort: Effort) => (effort ? EFFORT_TEXT[effort] : NO_EFFORT);

export const KIND_TEXT: Record<AdminModel["kind"], string> = {
  text: "Metin",
  image: "Görsel",
  video: "Video",
};
