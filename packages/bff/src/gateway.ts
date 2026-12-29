// Servislere giden istekler. Hepsi gateway'den (Traefik) geçer.
import { createApiClient } from "@codit/api-client";

import type { Config } from "./config";
import { problem } from "./problem";
import { isVisitorIpKnown, visitorIp } from "./visitor-ip";

const TIMEOUT_MS = 5000;
// Cevabı gelmese de sayfanın açılabildiği istekler bundan uzun beklenmez.
const QUICK_TIMEOUT_MS = 1500;
// İlk denemeden sonra en fazla 2 tekrar, aralarında bu kadar beklenir.
const RETRY_WAITS_MS = [200, 600];
const TEMPORARY = [502, 503, 504];

// chat, cevap akmaya başlamadan önce model'i ve billing'i tekrar denemeleriyle çağırır.
const FIRST_BYTE_TIMEOUT_MS = 30_000;
// En büyük istek yüklenen görseldir, media-jobs onu 5 MB'ta keser. Next 10 MB'tan büyük gövdenin
// yalnızca başını verir ve bunu söylemez. Sınır ondan küçük olmasa yarım dosya iletilirdi.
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

  // Girişsiz okumalar için: kısa bekler, tekrar denemez. Servis kapalıyken sayfa takılmaz.
  function quickClient() {
    return createApiClient({ baseUrl: config.gatewayUrl(), headers: {}, fetch: sendOnce });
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

    // Gövde bayt olarak okunur, metne çevrilseydi görsel bozulurdu. Yavaş bağlantıda okuma uzun
    // sürebilir, bu yüzden aşağıdaki süreden önce biter.
    if (Number(request.headers.get("content-length")) > MAX_BODY_BYTES) return tooLarge();
    const body = request.method === "GET" ? undefined : await request.arrayBuffer();
    if (body && body.byteLength > MAX_BODY_BYTES) return tooLarge();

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

  return { gatewayClient, quickClient, relay };
}

function tooLarge() {
  return problem(413, "file_too_large");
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

async function addPageVisitorIp(request: Request) {
  if (!isVisitorIpKnown()) return;
  // Sayfalar da bu istemciyi kullanır ve ellerinde istek nesnesi yoktur.
  const { headers } = await import("next/headers");
  addVisitorIp(request.headers, await headers());
}

async function sendOnce(request: Request) {
  await addPageVisitorIp(request);
  return attempt(request, QUICK_TIMEOUT_MS);
}

async function send(request: Request) {
  await addPageVisitorIp(request);
  for (const wait of isRepeatable(request) ? RETRY_WAITS_MS : []) {
    const response = await attempt(request).catch(() => null);
    if (response && !TEMPORARY.includes(response.status)) return response;
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
  return attempt(request);
}

function attempt(request: Request, timeoutMs = TIMEOUT_MS) {
  // clone: gövde bir kez okunabilir, tekrar denemede yeniden gerekir.
  return fetch(request.clone(), { signal: AbortSignal.timeout(timeoutMs), cache: "no-store" });
}
