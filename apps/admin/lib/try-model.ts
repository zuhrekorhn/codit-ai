// Modele deneme isteği gönderir ve sonucu ekranda yazılacak cümleye çevirir. Tarayıcıda çalışır.
import type { AdminModel, TryResult } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";

import type { Failure } from "./failure";
import type { OptionKey } from "./image-options";
import { spendingText } from "./spending-text";

// Servis metin modelini 20, görsel modelini 25 saniye, panelin sunucusu da cevabı en fazla 30 saniye
// bekler. Tarayıcı onlardan önce vazgeçseydi asıl sonuç kaybolurdu.
const TIMEOUT_MS = 40_000;

// Görsel saklanmaz, yalnızca bu sekmenin belleğinde durur.
export type TriedImage = { blob: Blob; width: number; height: number; option: OptionKey };

// isRejected: model isteği kabul etmedi. Ayarı desteklemeyen model böyle cevap verir.
// spending: denemenin tutarını anlatan yazı. Servis sonuç dönmediyse null, nedeni text'te yazar.
// outputTokens: sağlayıcının saydığı çıkış. Katalogdan tahmin edildiyse null.
export type Tried =
  | {
      ok: true;
      answer: string;
      latencyMs: number;
      spending: string;
      image: TriedImage | null;
      outputTokens: number | null;
    }
  | ({ ok: false; isRejected: boolean; spending: string | null } & Failure);

// Modelin kendi hatası. Adları sözleşmedeki TryResult.error'dan gelir.
const MODEL_ERRORS: Record<string, string> = {
  unknown_model: "LiteLLM ya da sağlayıcı bu model adını tanımıyor.",
  auth_failed: "Sağlayıcı API anahtarını kabul etmedi. LiteLLM'deki anahtarı kontrol et.",
  rate_limited: "Sağlayıcının hız sınırı doldu. Biraz sonra yeniden dene.",
  rejected: "Sağlayıcı isteği reddetti.",
  timeout: "Model zamanında cevap vermedi.",
  provider_error: "Sağlayıcı hata verdi ya da cevap yarıda kaldı.",
};

// Modele hiç gidilmeyen durumlar.
const NOT_TRIED: Record<number, string> = {
  401: "Oturumun bitmiş, model denenmedi.",
  403: "Bu hesabın yönetim paneline yetkisi yok.",
  404: "Model bulunamadı.",
  503: "Şu an LiteLLM'e ulaşılamıyor, model denenmedi. Biraz sonra yeniden dene.",
};

const NO_BUDGET =
  "Denemelerin ve soru setlerinin bu ayki harcama sınırı doldu, model denenmedi. Sınır ay başında sıfırlanır.";

const UNKNOWN =
  "Sonuç alınamadı, ama deneme modele gitmiş olabilir. Gerçek modelde her deneme ücretlidir.";

// Servis seçilen satırı boyut tablosunda bulamadı. Tablo bu arada değişmiş olabilir.
const NO_OPTION = "Bu oran ve kalite boyut tablosunda yok. Sayfayı yenile ya da tabloyu doldur.";

// Metin modeli: effort verilmezse kayıtlı ayarıyla, null verilirse ayarsız denenir.
// Görsel modeli: option, tablonun hangi satırıyla görsel isteneceği.
export async function tryModel(
  id: string,
  effort?: AdminModel["reasoning_effort"],
  option?: OptionKey,
): Promise<Tried> {
  const body = option
    ? { options: option }
    : effort === undefined
      ? undefined
      : { reasoning_effort: effort };
  try {
    const { data, error, response } = await browserClient().POST(
      "/v1/admin/models/{model_id}/try",
      { params: { path: { model_id: id } }, body, signal: AbortSignal.timeout(TIMEOUT_MS) },
    );
    if (!data) {
      if (error?.code === "eval_budget_exceeded") return failed(NO_BUDGET);
      if (error?.code === "image_options_incomplete") return failed(NO_OPTION);
      return failed(NOT_TRIED[response.status] ?? UNKNOWN, response.status === 401);
    }
    return triedOf(data, option);
  } catch {
    return failed(UNKNOWN);
  }
}

// Sistem promptunun bir sürümü bir metin modeliyle ve yöneticinin sorusuyla denenir.
export async function tryPrompt(
  version: string,
  modelId: string,
  question: string,
  webSearch: boolean,
): Promise<Tried> {
  try {
    const { data, error, response } = await browserClient().POST(
      "/v1/admin/system-prompts/{version}/try",
      {
        params: { path: { version } },
        body: { model_id: modelId, question, web_search: webSearch },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (!data) {
      if (error?.code === "eval_budget_exceeded") return failed(NO_BUDGET);
      if (error?.code === "validation_failed" && webSearch) return failed(NO_SEARCH_PRICE);
      const text = { ...NOT_TRIED, ...PROMPT_NOT_TRIED }[response.status] ?? UNKNOWN;
      return failed(text, response.status === 401);
    }
    return triedOf(data);
  } catch {
    return failed(UNKNOWN);
  }
}

const NO_SEARCH_PRICE =
  "Bu modelle arama denenemez. Arama yalnızca OpenAI'ın metin modelinde ve fiyatına arama ücreti girilmişse çalışır.";

const PROMPT_NOT_TRIED: Record<number, string> = {
  404: "Sürüm ya da model bulunamadı. Sayfayı yenile.",
  422: "Bu model seçilemez, prompt yalnızca metin modeliyle denenir.",
};

// Servisin cevabını ekranda yazılacak sonuca çevirir. option verilmişse görsel istenmiştir.
function triedOf(data: TryResult, option?: OptionKey): Tried {
  const spending = spendingText(data, option !== undefined);
  if (data.error === null) {
    return {
      ok: true,
      answer: data.answer ?? "",
      latencyMs: data.latency_ms,
      spending,
      image: option ? imageOf(data.image, option) : null,
      outputTokens:
        data.usage && !data.usage.estimated_from_catalog ? data.usage.output_tokens : null,
    };
  }
  const text = MODEL_ERRORS[data.error] ?? "Model denenirken bir hata oldu.";
  return { ...failed(text), isRejected: data.error === "rejected", spending };
}

// Servis görseli base64 olarak gönderir. Tarayıcı onu sayfaya Blob adresiyle (blob:) koyar.
function imageOf(image: TryResult["image"], option: OptionKey): TriedImage | null {
  if (!image) return null;
  const bytes = Uint8Array.from(atob(image.data_base64), (char) => char.charCodeAt(0));
  const blob = new Blob([bytes], { type: image.content_type });
  return { blob, width: image.width, height: image.height, option };
}

function failed(text: string, signedOut = false) {
  return { ok: false as const, isRejected: false, spending: null, text, signedOut };
}
