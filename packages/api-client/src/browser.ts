// Tarayıcıdan servislere giden istekler. Token'ı uygulamanın app/api/v1/[...path] adresi ekler.
import { createApiClient } from "./index";

export function browserClient() {
  return createApiClient({ baseUrl: `${location.origin}/api` });
}
