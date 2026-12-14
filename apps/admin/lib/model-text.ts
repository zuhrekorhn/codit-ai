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

export const KIND_TEXT: Record<AdminModel["kind"], string> = {
  text: "Metin",
  image: "Görsel",
  video: "Video",
};
