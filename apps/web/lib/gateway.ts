// Servislere giden istekler. Hepsi gateway'den (Traefik) geçer.
import { createApiClient } from "@codit/api-client";

import { config } from "./config";

const TIMEOUT_MS = 5000;
// İlk denemeden sonra en fazla 2 tekrar, aralarında bu kadar beklenir.
const RETRY_WAITS_MS = [200, 600];
const TEMPORARY = [502, 503, 504];

export function gatewayClient(accessToken: string) {
  return createApiClient({
    baseUrl: config.gatewayUrl(),
    headers: { Authorization: `Bearer ${accessToken}` },
    fetch: send,
  });
}

// İki kez çalışması zarar vermeyen istekler. POST /v1/me var olan profili yeniden açmaz.
function isRepeatable(request: Request) {
  return request.method === "GET" || new URL(request.url).pathname === "/v1/me";
}

async function send(request: Request) {
  for (const wait of isRepeatable(request) ? RETRY_WAITS_MS : []) {
    const response = await attempt(request).catch(() => null);
    if (response && !TEMPORARY.includes(response.status)) return response;
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
  return attempt(request);
}

function attempt(request: Request) {
  // clone: gövde bir kez okunabilir, tekrar denemede yeniden gerekir.
  return fetch(request.clone(), { signal: AbortSignal.timeout(TIMEOUT_MS), cache: "no-store" });
}
