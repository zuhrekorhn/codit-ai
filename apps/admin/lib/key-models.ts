// Hangi model hangi anahtarda kullanılıyor. Tarayıcıda çalışır: listeyi sağlayıcı verdiği için
// yavaştır, sayfa onu beklemeden açılır.
import type { AdminModel, SavedProviderKey } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import { type Failure, TIMEOUT_MS } from "./failure";
import { FORBIDDEN, type KeyProvider, SIGNED_OUT } from "./provider-key";
import { inUseText } from "./switch-provider";

// opened: anahtarın açtığı modeller. closed: onlardan bu anahtarda kapatılanlar.
export type KeyAccess = { opened: string[]; closed: string[] };
export type AccessByKey = Record<string, KeyAccess>;
// closing: modeli çalıştıran başka anahtar yok, kullanıcılara da kapansın mı diye sorulur.
export type Saved = { saved: true } | { closing: true } | { failure: Failure };

// Okunamazsa null döner.
export async function loadKeyModels(provider: KeyProvider): Promise<AccessByKey | null> {
  try {
    const { data } = await browserClient().GET("/v1/admin/providers/{provider}/key-models", {
      params: { path: { provider } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!data) return null;
    return Object.fromEntries(
      data.items.map((item) => [
        item.key_id,
        { opened: item.model_ids, closed: item.closed_model_ids },
      ]),
    );
  } catch {
    return null;
  }
}

const failed = (text: string): Saved => ({ failure: { text, signedOut: false } });
const UNKNOWN = failed(
  "Sonuç alınamadı, değişiklik yapılmış olabilir. Tekrar denemende sakınca yok.",
);

export async function setKeyModel(
  provider: KeyProvider,
  key: SavedProviderKey,
  model: AdminModel,
  isOpen: boolean,
  closeModels = false,
): Promise<Saved> {
  try {
    const { error, response } = await browserClient().PUT(
      "/v1/admin/providers/{provider}/keys/{key_id}/models/{model_id}",
      {
        params: { path: { provider, key_id: key.id, model_id: model.id } },
        body: { is_open: isOpen, close_models: closeModels },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (response.ok) return { saved: true };
    if (response.status === 401) return { failure: SIGNED_OUT };
    if (response.status === 403) return { failure: FORBIDDEN };
    if (response.status === 404) return failed("Bu anahtar ya da model artık yok. Sayfayı yenile.");
    if (error?.code === "models_would_close") return { closing: true };
    if (error?.code === "model_not_opened") {
      return failed(`${key.name} bu modeli açmıyor, orada kullanılamaz.`);
    }
    const used = inUseText(error, [model]);
    return used ? failed(used) : UNKNOWN;
  } catch {
    return UNKNOWN;
  }
}

export const isUsed = (access: KeyAccess | undefined, modelId: string) =>
  Boolean(access?.opened.includes(modelId) && !access.closed.includes(modelId));
