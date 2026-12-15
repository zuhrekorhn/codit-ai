// @vitest-environment node
// Tarayıcı ile servisler arasındaki kapının testleri.
import { sealData } from "iron-session";
import { beforeEach, expect, test, vi } from "vitest";

import { servers, SESSION_SECRET, startFakeServers, WEB } from "@/test/fake-servers";

import { DELETE, GET, PATCH, POST, PUT } from "./route";

const CONVERSATIONS = "/v1/workspaces/w1/conversations";

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
});

async function browserRequest(path: string, init: RequestInit = {}) {
  const session = { accessToken: "erisim", refreshToken: "yenileme", expiresAt: 0 };
  const cookie = `codit_session=${await sealData(session, { password: SESSION_SECRET })}`;
  return new Request(`${WEB}/api${path}`, {
    ...init,
    headers: { cookie, origin: WEB, ...init.headers },
  });
}

function ask(headers: HeadersInit = {}) {
  const body = JSON.stringify({ content: [{ type: "text", text: "Merhaba" }] });
  return browserRequest(CONVERSATIONS, {
    method: "POST",
    body,
    headers: { "content-type": "application/json", "idempotency-key": "k1", ...headers },
  });
}

test("istek token eklenerek iletilir, çerez servise gitmez", async () => {
  let received: Request | undefined;
  servers.service = (request) => {
    received = request.clone();
    return Response.json({ items: [] }, { status: 200 });
  };

  const response = await POST(await ask());

  expect(response.status).toBe(200);
  expect(received?.url).toBe(`http://127.0.0.1:8000${CONVERSATIONS}`);
  expect(received?.headers.get("authorization")).toBe("Bearer erisim");
  expect(received?.headers.get("idempotency-key")).toBe("k1");
  expect(received?.headers.get("cookie")).toBeNull();
  expect(await received?.json()).toEqual({ content: [{ type: "text", text: "Merhaba" }] });
});

test("adresteki sorgu da iletilir", async () => {
  let url = "";
  servers.service = (request) => {
    url = request.url;
    return Response.json({});
  };

  await GET(await browserRequest(`${CONVERSATIONS}?limit=5`));

  expect(url).toBe(`http://127.0.0.1:8000${CONVERSATIONS}?limit=5`);
});

test("ad değiştirme gövdesiyle iletilir", async () => {
  let received: Request | undefined;
  servers.service = (request) => {
    received = request.clone();
    return Response.json({ id: "c1", title: "Yeni ad" });
  };
  const body = JSON.stringify({ title: "Yeni ad" });

  const response = await PATCH(
    await browserRequest(`${CONVERSATIONS}/c1`, { method: "PATCH", body }),
  );

  expect(response.status).toBe(200);
  expect(received?.method).toBe("PATCH");
  expect(await received?.json()).toEqual({ title: "Yeni ad" });
});

test("beğeni gövdesiyle iletilir", async () => {
  let received: Request | undefined;
  servers.service = (request) => {
    received = request.clone();
    return Response.json({ id: "m1", rating: null });
  };
  const path = "/v1/workspaces/w1/messages/m1/rating";

  const response = await PUT(
    await browserRequest(path, { method: "PUT", body: JSON.stringify({ rating: null }) }),
  );

  expect(response.status).toBe(200);
  expect(received?.method).toBe("PUT");
  expect(await received?.json()).toEqual({ rating: null });
});

test("silmenin gövdesiz 204 cevabı olduğu gibi döner", async () => {
  servers.service = () => new Response(null, { status: 204 });

  const response = await DELETE(await browserRequest(`${CONVERSATIONS}/c1`, { method: "DELETE" }));

  expect(response.status).toBe(204);
  expect(servers.calls[0]).toMatchObject({ method: "DELETE", path: `${CONVERSATIONS}/c1` });
});

test("başka bir siteden gelen istek sohbet silemez", async () => {
  const headers = { origin: "https://kotu.example" };

  const response = await DELETE(
    await browserRequest(`${CONVERSATIONS}/c1`, { method: "DELETE", headers }),
  );

  expect(response.status).toBe(403);
  expect(servers.calls).toEqual([]);
});

test("cevap bitmesi beklenmeden parça parça iletilir", async () => {
  let service!: ReadableStreamDefaultController<Uint8Array>;
  const answer = new ReadableStream<Uint8Array>({
    start: (controller) => void (service = controller),
  });
  servers.service = () =>
    new Response(answer, { headers: { "content-type": "text/event-stream; charset=utf-8" } });

  const response = await POST(await ask());
  const reader = response.body!.getReader();
  service.enqueue(new TextEncoder().encode("ilk parça"));

  // Servis akışı henüz kapatmadı, ilk parça yine de geldi.
  expect(new TextDecoder().decode((await reader.read()).value)).toBe("ilk parça");
  expect(response.headers.get("content-type")).toBe("text/event-stream; charset=utf-8");
  // Sıkıştırma parçaları biriktirirdi.
  expect(response.headers.get("cache-control")).toContain("no-transform");
});

test("servisin hatası olduğu gibi döner", async () => {
  servers.service = () => Response.json({ code: "insufficient_credit" }, { status: 402 });

  const response = await POST(await ask());

  expect(response.status).toBe(402);
  expect(await response.json()).toEqual({ code: "insufficient_credit" });
});

test("oturum yoksa servise gidilmez", async () => {
  const response = await GET(await browserRequest(CONVERSATIONS, { headers: { cookie: "" } }));

  expect(response.status).toBe(401);
  expect(await response.json()).toMatchObject({ code: "unauthenticated" });
  expect(servers.calls).toEqual([]);
});

test("başka bir siteden gelen istek mesaj gönderemez", async () => {
  const response = await POST(await ask({ origin: "https://kotu.example" }));

  expect(response.status).toBe(403);
  expect(servers.calls).toEqual([]);
});

test("gateway'e ulaşılamazsa 502 döner", async () => {
  servers.service = () => {
    throw new TypeError("fetch failed");
  };

  const response = await POST(await ask());

  expect(response.status).toBe(502);
  expect(await response.json()).toMatchObject({ code: "service_unavailable" });
});

test("cevap vermeyen servis sonsuza kadar beklenmez", async () => {
  vi.useFakeTimers();
  let called!: () => void;
  const calling = new Promise<void>((resolve) => (called = resolve));
  servers.service = (request) => {
    called();
    return new Promise((_, reject) =>
      request.signal.addEventListener("abort", () => reject(request.signal.reason)),
    );
  };

  const pending = POST(await ask());
  await calling;
  await vi.advanceTimersByTimeAsync(30_000);

  expect((await pending).status).toBe(502);
  vi.useRealTimers();
});

test("tarayıcı vazgeçince servise giden istek de kesilir", async () => {
  const browser = new AbortController();
  let received!: Request;
  servers.service = (request) => {
    received = request;
    return new Response(new ReadableStream());
  };

  await POST(new Request(await ask(), { signal: browser.signal }));
  browser.abort();

  expect(received.signal.aborted).toBe(true);
});

test("IP servise iletilir, tarayıcının uydurduğu adres iletilmez", async () => {
  const received: (string | null)[] = [];
  servers.service = (request) => {
    received.push(request.headers.get("x-forwarded-for"));
    return Response.json({});
  };
  const headers = { "x-forwarded-for": "198.51.100.1", "cf-connecting-ip": "203.0.113.7" };

  await GET(await browserRequest(CONVERSATIONS, { headers }));
  vi.stubEnv("CLIENT_IP_HEADER", "cf-connecting-ip");
  await GET(await browserRequest(CONVERSATIONS, { headers }));

  expect(received).toEqual([null, "203.0.113.7"]);
});
