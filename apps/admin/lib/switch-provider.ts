// Bir sağlayıcının modellerini birlikte kapatır ya da açar. Tarayıcıda çalışır.
import type { AdminModel } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { Outcome } from "@/components/operation-dialog";

import { CHANGE_RULES_FIRST, type StatusChange } from "./change-status";
import { TIMEOUT_MS } from "./failure";
import type { Provider } from "./providers";
import { ruleName } from "./rule-text";

const FAILED: Record<number, string> = {
  401: "Oturumun bitmiş, modeller değişmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
};
const UNKNOWN = {
  unknown: "Sonuç alınamadı, işlem yapılmış olabilir. Tekrar denersen iki kez yapılmaz.",
};

// models, kimliklerin yerine ad yazmak içindir.
export async function switchProvider(
  provider: Provider,
  change: StatusChange,
  models: AdminModel[],
): Promise<Outcome> {
  const options = { params: { path: { provider } }, signal: AbortSignal.timeout(TIMEOUT_MS) };
  try {
    const { data, error, response } =
      change === "activate"
        ? await browserClient().POST("/v1/admin/providers/{provider}/activate", options)
        : await browserClient().POST("/v1/admin/providers/{provider}/deactivate", options);
    if (data)
      return {
        done: doneText(
          change,
          data.changed.length,
          data.skipped.map((id) => nameOf(id, models)),
        ),
      };
    const used = inUseText(error, models);
    if (used) return { failure: { text: used, signedOut: false } };
    const text = FAILED[response.status];
    return text ? { failure: { text, signedOut: response.status === 401 } } : UNKNOWN;
  } catch {
    return UNKNOWN;
  }
}

const nameOf = (id: string, models: AdminModel[]) =>
  models.find((model) => model.id === id)?.display_name ?? id;

// Modelleri kuralda kullanılan sağlayıcı kapatılamaz ve kaldırılamaz. Başka bir hataysa null döner.
export function inUseText(error: object | undefined, models: AdminModel[]): string | null {
  if (!error || !("models" in error) || !Array.isArray(error.models)) return null;
  const used = (error.models as { model_id: string; used_in_rules: string[] }[]).map(
    ({ model_id: id, used_in_rules: rules }) =>
      `${nameOf(id, models)} (${rules.map(ruleName).join(", ")})`,
  );
  return `Hiçbir model kapatılmadı, çünkü şunlar kurallarda kullanılıyor: ${used.join("; ")}. ${CHANGE_RULES_FIRST}`;
}

function doneText(change: StatusChange, count: number, skipped: string[]) {
  const done = `${count} model ${change === "activate" ? "açıldı" : "kapatıldı"}.`;
  if (skipped.length === 0) return done;
  return `${done} Boyut tablosu hazır olmadığı için açılamayanlar: ${skipped.join(", ")}.`;
}
