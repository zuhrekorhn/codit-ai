// Tarayıcıda çalışır: soruyu gönderir, akan cevabı okur, durdurur ve yeniden ister, bağlantı koparsa cevabı bekler.
// Kuralları contracts/openapi/chat.yaml'ın başında ve contracts/openapi/README.md'nin 3. bölümünde.
import type {
  FinishReason,
  Message,
  StreamDelta,
  StreamDone,
  StreamError,
  StreamMeta,
  StreamSearch,
  WebSource,
} from "@codit/api-client";
import { EventSourceParserStream } from "eventsource-parser/stream";

import type { Renewed } from "@/app/auth/renew/route";

import {
  getMessage,
  postCancel,
  postImage,
  postQuestion,
  postRegenerate,
  type Question,
} from "./chat-api";
import { type ImageAnswer, imageOf, isOpen, textOf } from "./turns";

// Misafirin deneme oturumunu açar. Başarılıysa null, değilse hata kodunu döner.
export type StartTrial = () => Promise<string | null>;

export type AnswerEvent =
  | {
      type: "started";
      conversationId: string;
      messageId: string;
      seq: number;
      variant: number;
      modelId: string | null;
      // Cevap bir görselse vardır. Metin olarak sorulan soruya da görsel gelebilir (ADR 0018).
      image?: ImageAnswer;
      // Kredi tam uzunluktaki cevaba yetmedi. Yalnızca akan cevapta bilinir.
      isShortened?: boolean;
      // Kredi web aramasına yetmedi. O da yalnızca akan cevapta bilinir.
      isSearchUnpaid?: boolean;
    }
  // Cevabın yeni parçası.
  | { type: "text"; text: string }
  // İnternette arama başladı ya da bitti.
  | { type: "searching"; isSearching: boolean }
  // Bağlantı koptu. Cevap sunucuda hazırlanmaya devam ediyor.
  | { type: "waiting"; messageId: string }
  // Görsel oluşturuluyor.
  | { type: "generating" }
  // text doluysa cevabın tamamıdır, o ana kadar gelen parçaların yerine geçer.
  // modelId: seçilen model hata verdiyse cevabı yedek model yazmış olabilir.
  | {
      type: "finished";
      finishReason: FinishReason;
      modelId: string | null;
      text?: string;
      // İnternette arandıysa vardır.
      sources?: WebSource[];
    }
  // Soru kaydedildi ama cevap üretilemedi.
  | { type: "failed"; code: string }
  // Soru kaydedilmedi, kullanıcı yeniden gönderebilir.
  | ({ type: "rejected" } & Refusal);
// limit: mesaj uzunsa izin verilen en fazla karakter.
export type Refusal = { code: string; limit?: number };

const ATTEMPT_WAITS_MS = [0, 1000, 3000];
// Arayüzün sunucusu 30 saniyede vazgeçiyor, tarayıcı ondan biraz uzun bekler.
const REPLY_TIMEOUT_MS = 40_000;
// Sunucu 15 saniyede bir boş satır yolluyor. Üç tanesi gelmediyse bağlantı kopmuştur.
const SILENCE_MS = 45_000;
const POLL_MS = 2000;
const POLL_TIMEOUT_MS = 10_000;
const CANCEL_TIMEOUT_MS = 10_000;
// Yarıda kalan cevabı chat'in bekçi görevi en geç 8 dakikada kapatıyor. Görsel media-jobs'ta en geç
// 6 dakikada biter, olay gelmezse bekçi 3 dakika sonra işe bakar.
const GIVE_UP_MS = 10 * 60_000;

// startTrial yalnızca misafirde vardır.
export function ask(question: Question, startTrial?: StartTrial) {
  const { workspaceId, image } = question;
  // Misafir görsel isteyemez. Arayüz ona kayıt penceresini açar, buraya gelmez.
  if (image && !workspaceId) return rejectedAs("unauthenticated");
  const request = withLiveKey(question.key, (key) =>
    reach((options) =>
      image && workspaceId
        ? postImage(workspaceId, { ...question, key, image }, options)
        : postQuestion({ ...question, key }, options),
    ),
  );
  return answerTo(question.workspaceId, request, startTrial);
}

// messageId: son sorunun cevabı. Yeni cevap onun yanına yeni bir sürüm olarak yazılır.
export function regenerate(workspaceId: string | null, messageId: string, key: string) {
  const request = withLiveKey(key, (liveKey) =>
    reach((options) => postRegenerate(workspaceId, messageId, liveKey, options)),
  );
  return answerTo(workspaceId, request);
}

// Başlatılamayan görselin anahtarı sunucuda ölür. Geri dönen soru aynı anahtarla yeniden
// gönderilince reddedilir, o zaman yeni bir anahtarla bir kez daha gönderilir. Buna yalnızca ilk
// denemede bakılır. Sonrakilerde aynı anahtarlı istek hâlâ sürüyor olabilir, yeni anahtar ikinci
// bir görsel açardı.
function withLiveKey(key: string, send: (key: string) => Promise<Reply>) {
  let current = key;
  let isFirst = true;
  return async () => {
    const reply = await send(current);
    const isDead = isFirst && isRefused(reply, "idempotency_key_reused");
    isFirst = false;
    if (!isDead) return reply;
    current = crypto.randomUUID();
    return send(current);
  };
}

async function* answerTo(
  workspaceId: string | null,
  request: () => Promise<Reply>,
  startTrial?: StartTrial,
): AsyncGenerator<AnswerEvent> {
  for (const wait of ATTEMPT_WAITS_MS) {
    await sleep(wait);
    const reply = startTrial ? await withTrial(request, startTrial) : await withConsent(request);
    if (reply === "unreachable") continue;
    if (reply instanceof ReadableStream) {
      const left = yield* readStream(reply);
      if (left === "nothing") continue;
      if (left === "finished") return;
      yield { type: "waiting", messageId: left.messageId };
      yield* follow(workspaceId, left.messageId);
    } else if ("messageId" in reply) {
      yield { type: "waiting", messageId: reply.messageId };
      yield* follow(workspaceId, reply.messageId);
    } else if ("status" in reply && isOpen(reply)) {
      // Cevap bir görsel. Akmaz, bekleyen mesajla döner.
      yield started(reply);
      yield { type: "generating" };
      yield* follow(workspaceId, reply.id);
    } else if ("status" in reply) {
      yield* outcome(reply);
    } else {
      yield { type: "rejected", ...reply };
    }
    return;
  }
  yield { type: "rejected", code: "unreachable" };
}

// Arkada hazırlanan cevabı bitene kadar sorar.
export async function* follow(
  workspaceId: string | null,
  messageId: string,
): AsyncGenerator<AnswerEvent> {
  const deadline = Date.now() + GIVE_UP_MS;
  while (Date.now() < deadline) {
    const signal = AbortSignal.timeout(POLL_TIMEOUT_MS);
    const reply = await getMessage(workspaceId, messageId, { signal }).catch(() => null);
    if (reply?.data && !isOpen(reply.data)) return yield* outcome(reply.data);
    if (reply && [401, 403, 404].includes(reply.response.status)) {
      return yield { type: "failed", code: codeOf(reply.error) };
    }
    await sleep(POLL_MS);
  }
  yield { type: "failed", code: "answer_unreachable" };
}

// Cevabın durdurulmasını ister. Cevap bu çağrıyla değil, kendi akışında biter.
export async function cancel(workspaceId: string | null, messageId: string): Promise<boolean> {
  try {
    const signal = AbortSignal.timeout(CANCEL_TIMEOUT_MS);
    const { response } = await postCancel(workspaceId, messageId, { signal });
    return response.ok;
  } catch {
    return false;
  }
}

// Ziyaretçinin henüz oturumu yoksa ya da süresi dolmuşsa yenisi açılır ve soru aynı anahtarla bir
// kez daha gönderilir.
async function withTrial(request: () => Promise<Reply>, startTrial: StartTrial): Promise<Reply> {
  const reply = await request();
  if (!isRefused(reply, "unauthenticated")) return reply;
  const code = await startTrial();
  return code ? { code } : request();
}

// chat onay göremediyse token eski kalmış olabilir. Onay verilmişse token yenilenir ve istek bir kez
// daha gönderilir.
async function withConsent(request: () => Promise<Reply>): Promise<Reply> {
  const reply = await request();
  if (!isRefused(reply, "consent_required")) return reply;
  const renewed = await renewToken();
  if (renewed === "signed-out") return { code: "unauthenticated" };
  if (renewed?.is_consent_missing) return reply;
  const second = renewed && (await request());
  return !second || isRefused(second, "consent_required") ? { code: "consent_unverified" } : second;
}

function isRefused(reply: Reply, code: string) {
  return typeof reply === "object" && "code" in reply && reply.code === code;
}

async function renewToken(): Promise<Renewed | "signed-out" | null> {
  try {
    const request = new Request(`${location.origin}/auth/renew`, {
      method: "POST",
      signal: AbortSignal.timeout(REPLY_TIMEOUT_MS),
    });
    const response = await fetch(request);
    if (response.status === 401) return "signed-out";
    return response.ok ? ((await response.json()) as Renewed) : null;
  } catch {
    return null;
  }
}

type Reply =
  | "unreachable"
  | ReadableStream<Uint8Array<ArrayBuffer>>
  // Aynı anahtarlı ilk istek ulaşmış, cevabı hâlâ hazırlanıyor.
  | { messageId: string }
  // Aynı anahtarlı ilk isteğin cevabı bitmiş.
  | Message
  | Refusal;

type Options = { parseAs: "stream"; signal: AbortSignal };
type Result = {
  data?: ReadableStream<Uint8Array<ArrayBuffer>> | null;
  error?: unknown;
  response: Response;
};

async function reach(request: (options: Options) => Promise<Result>): Promise<Reply> {
  const waiting = new AbortController();
  const timer = setTimeout(() => waiting.abort(), REPLY_TIMEOUT_MS);
  try {
    const { data, error, response } = await request({ parseAs: "stream", signal: waiting.signal });
    // 502 ve 504: istek servise ulaşmadı ya da cevabı yolda kayboldu.
    if ([502, 504].includes(response.status)) return "unreachable";
    if (!data) return inProgress(error) ?? refusalOf(error);
    const isJson = response.headers.get("content-type")?.startsWith("application/json");
    return isJson ? ((await new Response(data).json()) as Message) : data;
  } catch {
    return "unreachable";
  } finally {
    clearTimeout(timer);
  }
}

// Akışı okur ve geriye ne kaldığını söyler. "nothing": akış daha başlamadan koptu.
async function* readStream(
  body: ReadableStream<Uint8Array<ArrayBuffer>>,
): AsyncGenerator<AnswerEvent, "nothing" | "finished" | { messageId: string }> {
  const events = body
    .pipeThrough(failWhenSilent())
    .pipeThrough(new TextDecoderStream())
    .pipeThrough(new EventSourceParserStream())
    .getReader();
  let messageId: string | undefined;
  try {
    for (let next = await events.read(); !next.done; next = await events.read()) {
      const data: unknown = JSON.parse(next.value.data);
      switch (next.value.event) {
        case "meta": {
          const meta = data as StreamMeta;
          messageId = meta.message_id;
          yield {
            type: "started",
            conversationId: meta.conversation_id,
            messageId,
            seq: meta.seq,
            variant: meta.variant,
            modelId: meta.model_id,
            isShortened: meta.shortened_by_credit,
            isSearchUnpaid: meta.web_search_off === "credit",
          };
          break;
        }
        case "delta":
          yield { type: "text", text: (data as StreamDelta).text };
          break;
        case "search":
          yield { type: "searching", isSearching: (data as StreamSearch).status === "started" };
          break;
        case "done": {
          const done = data as StreamDone;
          yield {
            type: "finished",
            finishReason: done.finish_reason,
            modelId: done.model_id,
            sources: done.web_search?.sources,
          };
          return "finished";
        }
        case "error":
          yield { type: "failed", code: (data as StreamError).code };
          return "finished";
      }
    }
  } catch {
    // Bağlantı koptu ya da sustu. Akışın done gelmeden kapanmasıyla aynı durum.
  } finally {
    void events.cancel().catch(() => {});
  }
  return messageId ? { messageId } : "nothing";
}

// Wi-Fi değişince bağlantı açık görünüp susabiliyor. O zaman tarayıcı kendiliğinden hata vermez.
function failWhenSilent() {
  let timer: ReturnType<typeof setTimeout>;
  const restart = (controller: TransformStreamDefaultController) => {
    clearTimeout(timer);
    timer = setTimeout(() => controller.error(new Error("silent")), SILENCE_MS);
  };
  return new TransformStream<Uint8Array<ArrayBuffer>, Uint8Array<ArrayBuffer>>({
    start: restart,
    transform(chunk, controller) {
      restart(controller);
      controller.enqueue(chunk);
    },
    flush: () => clearTimeout(timer),
  });
}

function started(message: Message): AnswerEvent {
  return {
    type: "started",
    conversationId: message.conversation_id,
    messageId: message.id,
    seq: message.seq,
    variant: message.variant,
    modelId: message.model_id,
    ...(message.image ? { image: imageOf(message, message.image) } : {}),
  };
}

function* outcome(message: Message): Generator<AnswerEvent> {
  yield started(message);
  if (message.status === "failed") {
    yield { type: "failed", code: message.error_code ?? "unknown" };
    return;
  }
  const finishReason = message.finish_reason ?? "stop";
  const finished = { type: "finished", finishReason, modelId: message.model_id } as const;
  yield { ...finished, text: textOf(message), sources: message.web_search?.sources };
}

async function* rejectedAs(code: string): AsyncGenerator<AnswerEvent> {
  yield { type: "rejected", code };
}

type Problem = { code?: string; message_id?: string; errors?: Refusal[] } | undefined;

function inProgress(error: unknown) {
  const problem = error as Problem;
  const isSameRequest = problem?.code === "request_in_progress" && problem.message_id;
  return isSameRequest ? { messageId: isSameRequest } : null;
}

// Doğrulama hatasında asıl neden errors içindedir (ör. too_long).
function codeOf(error: unknown) {
  const problem = error as Problem;
  return problem?.errors?.[0]?.code ?? problem?.code ?? "unknown";
}

function refusalOf(error: unknown): Refusal {
  const limit = (error as Problem)?.errors?.[0]?.limit;
  return { code: codeOf(error), ...(limit !== undefined && { limit }) };
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
