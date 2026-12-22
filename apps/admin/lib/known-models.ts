// Sağlayıcıların bilinen modelleri. Model ekleme formu bunlarla dolar.
import type { KnownModel } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// Liste okunamazsa null döner, form o zaman elle doldurulur.
export async function loadKnownModels(
  client: ReturnType<typeof gatewayClient>,
): Promise<KnownModel[] | null> {
  try {
    const { data } = await client.GET("/v1/admin/known-models");
    return data ? (data.items as KnownModel[]) : null;
  } catch (error) {
    logError("known_models_load_failed", error);
    return null;
  }
}
