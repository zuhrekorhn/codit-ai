// Servislere giden istekler. Hepsi gateway'den (Traefik) geçer.
import { createApiClient } from "@codit/api-client";

import type { Config } from "./config";
import { problem } from "./problem";
import { isVisitorIpKnown, visitorIp } from "./visitor-ip";

const TIMEOUT_MS = 5000;
// İlk denemeden sonra en fazla 2 tekrar, aralarında bu kadar beklenir.
const RETRY_WAITS_MS = [200, 600];
const TEMPORARY = [502, 503, 504];

// chat, cevap akmaya başlamadan önce model'i ve billing'i tekrar denemeleriyle çağırır.
const FIRST_BYTE_TIMEOUT_MS = 30_000;
// Gövde belleğe alınır. Servisin kabul ettiği en büyük gövde 5 MB'lık bir görseldir.
const MAX_BODY_BYTES = 6 * 1024 * 1024;
const RELAYED_HEADERS = ["accept", "content-type", "idempotency-key"];
// Görsel dosyasının cevabındaki başlıklar olduğu gibi tarayıcıya gider: indirme adı, güvenlik
// başlıkları ve 5 dakikalık özel önbellek (services/media-jobs/README.md).
const FILE_HEADERS = [
  "cache-control",
  "content-disposition",
  "content-security-policy",
  "cross-origin-resource-policy",
  "x-content-type-options",
];

export function createGateway(config: Config) {
  // accessToken misafirin isteklerinde yoktur, trialToken yalnızca onlarda ve sohbetini hesabına
  // bağlayan istekte vardır.
  function gatewayClient(accessToken: string | undefined, trialToken?: string) {
    return createApiClient({
      baseUrl: config.gatewayUrl(),
      headers: credentials(accessToken, trialToken),
      fetch: send,
    });
  }

  // Tarayıcının isteğini servise iletir. Cevabın gövdesini okumadan geri verir, bu yüzden akan
  // cevap burada birikmez. Tekrar deneme yok, ona tarayıcıdaki kod karar verir
  // (apps/web/lib/answer.ts).
  async function relay(request: Request, accessToken: string | undefined, trialToken?: string) {
    const { pathname, search } = new URL(request.url);
    const headers = new Headers(credentials(accessToken, trialToken));
    for (const name of RELAYED_HEADERS) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    addVisitorIp(headers, request.headers);
    const body = request.method === "GET" ? undefined : await readBody(request);
    if (body === null) return problem(413, "file_too_large");

    // Süre yalnızca cevap başlayana kadar işler, akan cevap dakikalarca sürebilir.
    const waiting = new AbortController();
    const timer = setTimeout(() => waiting.abort(), FIRST_BYTE_TIMEOUT_MS);
    try {
      const response = await fetch(config.gatewayUrl() + pathname.replace(/^\/api/, "") + search, {
        method: request.method,
        headers,
        body,
        signal: AbortSignal.any([request.signal, waiting.signal]),
        cache: "no-store",
      });
      const type = response.headers.get("content-type") ?? "application/octet-stream";
      return new Response(response.body, {
        status: response.status,
        headers: type.startsWith("image/")
          ? fileHeaders(type, response.headers)
          : // no-transform: Next cevabı sıkıştırmaz. Sıkıştırsaydı parçalar birikirdi.
            { "content-type": type, "cache-control": "no-store, no-transform" },
      });
    } finally {
      clearTimeout(timer);
    }
  }

  return { gatewayClient, relay };
}

// Baytlar olduğu gibi okunur, metne çevrilseydi görsel bozulurdu. Sınırı aşan gövdenin kalanı
// okunmaz, null döner.
async function readBody(request: Request) {
  const chunks: Uint8Array<ArrayBuffer>[] = [];
  let size = 0;
  const reader = request.body?.getReader();
  for (let part = await reader?.read(); part?.value; part = await reader?.read()) {
    size += part.value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader?.cancel();
      return null;
    }
    chunks.push(part.value);
  }
  return new Blob(chunks);
}

function fileHeaders(type: string, source: Headers) {
  const headers = new Headers({ "content-type": type });
  for (const name of FILE_HEADERS) {
    const value = source.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

function credentials(accessToken?: string, trialToken?: string): Record<string, string> {
  return {
    ...(accessToken && { authorization: `Bearer ${accessToken}` }),
    ...(trialToken && { "x-trial-token": trialToken }),
  };
}

// İki kez çalışması zarar vermeyen istekler. POST /v1/me var olan profili yeniden açmaz,
// DELETE /v1/me silinmiş hesaba yine başarılı cevap verir. Bağlanmış sohbet yeniden bağlanmaz.
function isRepeatable(request: Request) {
  const { pathname } = new URL(request.url);
  return (
    request.method === "GET" || pathname === "/v1/me" || pathname.endsWith("/conversations/claim")
  );
}

// Tarayıcının gönderdiği X-Forwarded-For hiç iletilmez, değeri hep burada yazılır.
function addVisitorIp(target: Headers, source: Headers) {
  const ip = visitorIp(source);
  if (ip) target.set("x-forwarded-for", ip);
}

async function send(request: Request) {
  if (isVisitorIpKnown()) {
    // Sayfalar da bu istemciyi kullanır ve ellerinde istek nesnesi yoktur.
    const { headers } = await import("next/headers");
    addVisitorIp(request.headers, await headers());
  }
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
