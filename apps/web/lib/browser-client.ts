// Tarayıcıdan servislere giden istekler. Token'ı app/api/v1/[...path] ekler.
import { createApiClient } from "@codit/api-client";

export function browserClient() {
  return createApiClient({ baseUrl: `${location.origin}/api` });
}
