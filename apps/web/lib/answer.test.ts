// Akan cevabı okuyan kodun testleri: normal akış, kopma, tekrar deneme ve hatalar.
import { beforeEach, expect, test, vi } from "vitest";

import { META, sse } from "@/test/sse";

import { type AnswerEvent, ask, follow, regenerate } from "./answer";

const STARTED = {
  type: "started",
  conversationId: "c1",
  messageId: "m1",
  seq: 1,
  variant: 1,
  modelId: "model",
};
// Akışın ilk olayı, kayıtlı mesajda olmayan bilgileri de taşır.
const STREAM_STARTED = { ...STARTED, isSearchUnpaid: false };
const QUESTION = {
  workspaceId: "w1",
  conversationId: null,
  modelId: null,
  isSearchOn: true,
  text: "Merhaba",
  key: "k1",
};

type Reply = Response | Error;
// Sunucunun sırayla vereceği cevaplar. Error, ağın koptuğunu gösterir.
let replies: Reply[];
let requests: { method: string; path: string; key: string | null; body: string }[];

beforeEach(() => {
  vi.useFakeTimers();
  replies = [];
  requests = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { method, headers, url } = request;
    const body = await request.text();
    const key = headers.get("idempotency-key");
    requests.push({ method, path: new URL(url).pathname, key, body });
    const reply = replies.shift() ?? new TypeError("Failed to fetch");
    if (reply instanceof Error) throw reply;
    return reply;
  });
  return () => vi.useRealTimers();
});

// Parçaları yollar. "açık" kalırsa bağlantı kapanmaz ama hiçbir şey de gelmez.
function stream(chunks: (string | Uint8Array<ArrayBuffer>)[], end: "kapan" | "açık" = "kapan") {
  const body = new ReadableStream<Uint8Array<ArrayBuffer>>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? new TextEncoder().encode(chunk) : chunk);
      }
      if (end === "kapan") controller.close();
    },
  });
  return new Response(body, { headers: { "content-type": "text/event-stream; charset=utf-8" } });
}

function message(status: string, fields: object = {}) {
  return Response.json({
    id: "m1",
    conversation_id: "c1",
    seq: 1,
    variant: 1,
    status,
    content: null,
    model_id: "model",
    ...fields,
  });
}

const completed = () =>
  message("completed", { content: [{ type: "text", text: "Selam!" }], finish_reason: "stop" });

function problem(status: number, code: string, fields: object = {}) {
  return Response.json({ code, ...fields }, { status });
}

async function collect(events: AsyncIterable<AnswerEvent>) {
  const collected: AnswerEvent[] = [];
  const reading = (async () => {
    for await (const event of events) collected.push(event);
  })();
  await vi.runAllTimersAsync();
  await reading;
  return collected;
}

test("ilk mesaj sohbeti açar, cevap parça parça gelir", async () => {
  const done = { message_id: "m1", status: "completed", finish_reason: "stop", model_id: "model" };
  replies = [
    stream([
      sse("meta", META),
      sse("delta", { text: "Mer" }),
      ": ping\n\n",
      sse("delta", { text: "haba" }) + sse("done", done),
    ]),
  ];

  expect(await collect(ask(QUESTION))).toEqual([
    STREAM_STARTED,
    { type: "text", text: "Mer" },
    { type: "text", text: "haba" },
    { type: "finished", finishReason: "stop", modelId: "model" },
  ]);
  expect(requests).toEqual([
    {
      method: "POST",
      path: "/api/v1/workspaces/w1/conversations",
      key: "k1",
      body: JSON.stringify({
        content: [{ type: "text", text: "Merhaba" }],
        selection_mode: "auto",
        selected_model_id: null,
        web_search: true,
      }),
    },
  ]);
});

test("sonraki mesaj aynı sohbete gider", async () => {
  replies = [problem(404, "not_found")];

  await collect(ask({ ...QUESTION, conversationId: "c1" }));

  expect(requests[0]?.path).toBe("/api/v1/workspaces/w1/conversations/c1/messages");
});

test("ağ bir harfi ortasından bölse de metin bozulmaz", async () => {
  const bytes = new TextEncoder().encode(
    sse("meta", META) +
      sse("delta", { text: "ğüş" }) +
      sse("done", { message_id: "m1", finish_reason: "stop" }),
  );
  replies = [stream(Array.from(bytes, (byte) => Uint8Array.of(byte)))];

  expect(await collect(ask(QUESTION))).toContainEqual({ type: "text", text: "ğüş" });
});

test("akış sırasındaki hata kodu iletilir", async () => {
  const error = { message_id: "m1", code: "provider_error", trace_id: "t1" };
  replies = [stream([sse("meta", META), sse("error", error)])];

  expect(await collect(ask(QUESTION))).toEqual([
    STREAM_STARTED,
    { type: "failed", code: "provider_error" },
  ]);
});

test("arama durumu ve kaynaklar akıştan okunur", async () => {
  const sources = [{ url: "https://tcmb.gov.tr/kur", title: "Kurlar" }];
  const done = { message_id: "m1", finish_reason: "stop", model_id: "model" };
  replies = [
    stream([
      sse("meta", { ...META, web_search_off: null }),
      sse("search", { status: "started" }),
      sse("search", { status: "failed" }),
      sse("done", { ...done, web_search: { sources } }),
    ]),
  ];

  expect(await collect(ask(QUESTION))).toEqual([
    STREAM_STARTED,
    { type: "searching", isSearching: true },
    { type: "searching", isSearching: false },
    { type: "finished", finishReason: "stop", modelId: "model", sources },
  ]);
});

test.each([
  ["kredi yetmiyor", problem(402, "insufficient_credit"), "insufficient_credit"],
  [
    "mesaj çok uzun",
    problem(422, "validation_failed", { errors: [{ field: "content", code: "too_long" }] }),
    "too_long",
  ],
  ["hız sınırı doldu", problem(429, "rate_limited"), "rate_limited"],
  ["sağlayıcı yok", problem(503, "service_unavailable"), "service_unavailable"],
  ["JSON olmayan hata", new Response("<h1>hata</h1>", { status: 500 }), "unknown"],
])("%s: soru kaydedilmedi, tekrar denenmez", async (_, reply, code) => {
  replies = [reply];

  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code }]);
  expect(requests).toHaveLength(1);
});

test("uzun mesajda sunucunun izin verdiği karakter sayısı da gelir", async () => {
  const errors = [{ field: "content", code: "too_long", limit: 2_500 }];
  replies = [problem(422, "validation_failed", { errors })];

  expect(await collect(ask(QUESTION))).toEqual([
    { type: "rejected", code: "too_long", limit: 2_500 },
  ]);
});

test("akış yarıda koparsa cevap mesajdan okunur", async () => {
  replies = [
    stream([sse("meta", META), sse("delta", { text: "Se" })]),
    message("streaming"),
    new TypeError("Failed to fetch"), // İnternet bir süre yok.
    completed(),
  ];

  expect(await collect(ask(QUESTION))).toEqual([
    STREAM_STARTED,
    { type: "text", text: "Se" },
    { type: "waiting", messageId: "m1" },
    STARTED,
    { type: "finished", finishReason: "stop", modelId: "model", text: "Selam!" },
  ]);
  expect(requests[1]).toMatchObject({ method: "GET", path: "/api/v1/workspaces/w1/messages/m1" });
});

test("bağlantı açık görünüp susarsa da kopmuş sayılır", async () => {
  replies = [stream([sse("meta", META)], "açık"), completed()];

  expect((await collect(ask(QUESTION))).at(-1)).toMatchObject({ type: "finished" });
});

test("istek ulaşmazsa aynı anahtarla yeniden denenir", async () => {
  replies = [
    new TypeError("Failed to fetch"),
    problem(502, "service_unavailable"),
    problem(409, "request_in_progress", { message_id: "m1" }),
    completed(),
  ];

  expect(await collect(ask(QUESTION))).toEqual([
    { type: "waiting", messageId: "m1" },
    STARTED,
    { type: "finished", finishReason: "stop", modelId: "model", text: "Selam!" },
  ]);
  expect(requests.slice(0, 3).map(({ key }) => key)).toEqual(["k1", "k1", "k1"]);
});

test("akış hiçbir şey göndermeden koparsa aynı anahtarla yeniden denenir", async () => {
  replies = [stream([]), completed()];

  expect((await collect(ask(QUESTION))).at(-1)).toMatchObject({ type: "finished" });
  expect(requests.map(({ method, key }) => [method, key])).toEqual([
    ["POST", "k1"],
    ["POST", "k1"],
  ]);
});

test("tekrarlanan isteğin cevabı hazırsa akış beklenmez", async () => {
  replies = [completed()];

  expect(await collect(ask(QUESTION))).toEqual([
    STARTED,
    { type: "finished", finishReason: "stop", modelId: "model", text: "Selam!" },
  ]);
});

test("üç denemede de ulaşılamazsa soru gönderilmemiş sayılır", async () => {
  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code: "unreachable" }]);
  expect(requests).toHaveLength(3);
});

test("arkada hata veren cevabın kodu okunur", async () => {
  replies = [message("failed", { error_code: "interrupted" })];

  expect(await collect(follow("w1", "m1"))).toEqual([
    STARTED,
    { type: "failed", code: "interrupted" },
  ]);
});

test("oturum bittiyse mesaj sorulmaya devam edilmez", async () => {
  replies = [problem(401, "unauthenticated")];

  expect(await collect(follow("w1", "m1"))).toEqual([{ type: "failed", code: "unauthenticated" }]);
  expect(requests).toHaveLength(1);
});

test("cevap hiç gelmezse sonsuza kadar sorulmaz", async () => {
  expect(await collect(follow("w1", "m1"))).toEqual([
    { type: "failed", code: "answer_unreachable" },
  ]);
});

const paths = () => requests.map(({ path }) => path);
const CONVERSATIONS = "/api/v1/workspaces/w1/conversations";

test("onay verilmiş ama token eskiyse token yenilenir ve soru aynı anahtarla gider", async () => {
  const renewed = Response.json({ is_consent_missing: false });
  replies = [problem(403, "consent_required"), renewed, completed()];

  expect((await collect(ask(QUESTION))).at(-1)).toMatchObject({ type: "finished" });
  expect(paths()).toEqual([CONVERSATIONS, "/auth/renew", CONVERSATIONS]);
  expect(requests[2]?.key).toBe("k1");
});

test("zorunlu onay gerçekten eksikse soru yeniden gönderilmez", async () => {
  const missing = Response.json({ is_consent_missing: true });
  replies = [problem(403, "consent_required"), missing];

  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code: "consent_required" }]);
  expect(paths()).toEqual([CONVERSATIONS, "/auth/renew"]);
});

test("yenilenen token da kabul edilmezse döngüye girilmez", async () => {
  const renewed = Response.json({ is_consent_missing: false });
  replies = [problem(403, "consent_required"), renewed, problem(403, "consent_required")];

  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code: "consent_unverified" }]);
  expect(requests).toHaveLength(3);
});

test("token yenilenirken oturumun kapandığı anlaşılırsa bu söylenir", async () => {
  replies = [problem(403, "consent_required"), problem(401, "unauthenticated")];

  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code: "unauthenticated" }]);
  expect(paths()).toEqual([CONVERSATIONS, "/auth/renew"]);
});

test("token yenilenemezse soru geri döner", async () => {
  replies = [problem(403, "consent_required"), problem(502, "service_unavailable")];

  expect(await collect(ask(QUESTION))).toEqual([{ type: "rejected", code: "consent_unverified" }]);
});

const SQUARE = { aspect: "square", quality: "medium" } as const;
const IMAGE_QUESTION = { ...QUESTION, image: SQUARE };
const CREATED_AT = "2026-12-21T10:00:00Z";
const IMAGE = { options: SQUARE, createdAt: CREATED_AT, fileIds: [] };
const imageMessage = (status: string, fields: object = {}, code = 200) =>
  Response.json(
    {
      id: "m1",
      conversation_id: "c1",
      seq: 1,
      variant: 1,
      status,
      kind: "image",
      image: SQUARE,
      files: [],
      content: null,
      model_id: "model",
      created_at: CREATED_AT,
      ...fields,
    },
    { status: code },
  );

test("görsel isteği görsel ucuna gider, görsel bitene kadar mesaj okunur", async () => {
  const files = [{ file_id: "f1" }];
  replies = [
    imageMessage("pending", {}, 201),
    imageMessage("pending"),
    imageMessage("completed", { files, finish_reason: "stop" }),
  ];

  expect(await collect(ask(IMAGE_QUESTION))).toEqual([
    { ...STARTED, image: IMAGE },
    { type: "generating" },
    { ...STARTED, image: { ...IMAGE, fileIds: ["f1"] } },
    { type: "finished", finishReason: "stop", modelId: "model", text: "" },
  ]);
  expect(paths()).toEqual([
    `${CONVERSATIONS}/images`,
    "/api/v1/workspaces/w1/messages/m1",
    "/api/v1/workspaces/w1/messages/m1",
  ]);
  expect(JSON.parse(requests[0]!.body)).toEqual({
    content: [{ type: "text", text: "Merhaba" }],
    image: SQUARE,
  });
});

test("açık sohbetteki görsel isteği o sohbetin görsel ucuna gider", async () => {
  replies = [imageMessage("failed", { error_code: "rejected" }, 201)];

  expect(await collect(ask({ ...IMAGE_QUESTION, conversationId: "c1" }))).toEqual([
    { ...STARTED, image: IMAGE },
    { type: "failed", code: "rejected" },
  ]);
  expect(paths()).toEqual([`${CONVERSATIONS}/c1/images`]);
});

test("yeniden oluşturulan görsel de bitene kadar okunur", async () => {
  replies = [imageMessage("pending", { variant: 2 }, 201), imageMessage("failed", { variant: 2 })];

  const events = await collect(regenerate("w1", "m0", "k2"));

  expect(events.map((event) => event.type)).toEqual(["started", "generating", "started", "failed"]);
});

test("misafirin görsel isteği gönderilmez", async () => {
  const guest = { ...IMAGE_QUESTION, workspaceId: null };

  expect(await collect(ask(guest))).toEqual([{ type: "rejected", code: "unauthenticated" }]);
  expect(requests).toHaveLength(0);
});

test("metin olarak sorulan soruya görsel gelebilir", async () => {
  replies = [imageMessage("pending", {}, 201), imageMessage("completed", { files: [] })];

  const events = await collect(ask(QUESTION));

  expect(paths()[0]).toBe(CONVERSATIONS);
  expect(events[0]).toEqual({ ...STARTED, image: IMAGE });
  expect(events[1]).toEqual({ type: "generating" });
});

test("ölmüş anahtarla geri dönen soru yeni anahtarla gönderilir", async () => {
  replies = [problem(422, "idempotency_key_reused"), imageMessage("completed", { files: [] })];

  await collect(ask(QUESTION));

  expect(requests).toHaveLength(2);
  expect(requests[1]!.key).not.toBe("k1");
});

test("cevabı yolda kaybolan isteğin anahtarı değişmez", async () => {
  replies = [new TypeError("koptu"), problem(422, "idempotency_key_reused")];

  expect(await collect(ask(QUESTION))).toEqual([
    { type: "rejected", code: "idempotency_key_reused" },
  ]);
  expect(requests.map(({ key }) => key)).toEqual(["k1", "k1"]);
});

test("eklenen görseller metinden sonra, metin yoksa tek başına gider", async () => {
  replies = [new Response(null, { status: 404 }), new Response(null, { status: 404 })];

  await collect(ask({ ...QUESTION, fileIds: ["f1", "f2"] }));
  await collect(ask({ ...QUESTION, text: "", fileIds: ["f1"] }));

  const [both, onlyImage] = requests.map(({ body }) => JSON.parse(body).content);
  const image = (file_id: string) => ({ type: "image", file_id });
  expect(both).toEqual([{ type: "text", text: "Merhaba" }, image("f1"), image("f2")]);
  expect(onlyImage).toEqual([image("f1")]);
});
