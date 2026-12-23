// Bir istek kaydını ekranda yazılacak hale çevirir.
import type { UsageRequest } from "@codit/api-client";

import { atLeastText, roundedUsdText } from "./usage-text";

export const ORIGIN_TEXT: Record<UsageRequest["origin"], string> = {
  member: "Üye",
  trial: "Misafir",
  deleted: "Silinmiş hesap",
  admin: "Yönetici denemesi",
  eval: "Soru seti",
  route: "Görsel isteği kontrolü",
  summary: "Sohbet özeti",
  script: "Ölçüm betiği",
};

// Görsel ve video istekleri sohbet cevaplarıyla aynı listede durur, türü yanına yazılır.
export function whoText(request: UsageRequest) {
  const origin = ORIGIN_TEXT[request.origin];
  return request.source === "media" ? `${origin}, görsel` : origin;
}

// Kodların anlamı contracts/events/README.md'de, "Hata kodları" bölümünde.
const ERROR_TEXT: Record<string, string> = {
  provider_error: "Sağlayıcı hata verdi ya da cevap yarıda kaldı",
  timeout: "Cevap süre sınırını aştı",
  model_unavailable: "Model servisi isteği kabul etmedi",
  connection_lost: "Model servisiyle bağlantı koptu",
  interrupted: "İstek tamamlanamadan yarıda kaldı",
  unknown_model: "LiteLLM ya da sağlayıcı bu model adını tanımıyor",
  auth_failed: "Sağlayıcı API anahtarını kabul etmedi",
  rate_limited: "Sağlayıcının hız sınırı doldu",
  rejected: "Sağlayıcı isteği reddetti",
  not_started: "Görsel çizilmeye başlamadan iptal edildi",
  save_failed: "Görsel geldi ama kaydedilemedi",
};

// Tanınmayan yeni kod olduğu gibi yazar.
export const errorText = (code: string) => ERROR_TEXT[code] ?? code;

type Result = { tone: "success" | "warning" | "muted" | "danger"; name: string; reason?: string };

export function resultOf({ status, error_code: code, finish_reason }: UsageRequest): Result {
  if (status === "failed") {
    return { tone: "danger", name: "Hata", reason: code === null ? undefined : errorText(code) };
  }
  if (finish_reason === "cancelled") return { tone: "muted", name: "Durduruldu" };
  if (finish_reason === "length") return { tone: "warning", name: "Uzunluk sınırında kesildi" };
  if (finish_reason === "content_filter") {
    return { tone: "warning", name: "Sağlayıcı içeriği engelledi" };
  }
  return { tone: "success", name: "Cevaplandı" };
}

// Dört haneli tutar. note, tutarın ne kadarının tahmin olduğunu ve eksikse nedenini söyler.
export function costOf({ cost, estimated_cost: estimated, cost_notes: notes }: UsageRequest) {
  // Tutarın öğrenilemeyen kısmı varsa 0 ücretsiz demek değildir.
  if (notes.includes("cost_unknown")) {
    if (cost === 0) return { amount: "Bilinmiyor", note: "sağlayıcı bildirmedi" };
    // Metinden sayılan cevapta görünmeyen parça düşünmedir.
    const missing = notes.includes("counted_text") ? "düşünme payı eksik" : "bir kısmı bilinmiyor";
    const guess = guessText(cost, estimated);
    return { amount: atLeastText(cost, 4), note: guess ? `${guess}, ${missing}` : missing };
  }
  if (cost === 0) return { amount: "Ücretsiz" };
  return { amount: roundedUsdText(cost, 4), note: guessText(cost, estimated) };
}

function guessText(cost: number, estimated: number) {
  if (estimated === 0) return undefined;
  return estimated < cost ? "bir kısmı tahmini" : "tahmini";
}

const SECONDS = new Intl.NumberFormat("tr", { maximumFractionDigits: 1 });

export function durationText(milliseconds: number | null) {
  if (milliseconds === null) return "—";
  if (milliseconds < 1000) return `${milliseconds}\u00a0ms`;
  if (milliseconds < 59_950) return `${SECONDS.format(milliseconds / 1000)}\u00a0sn`;
  const seconds = Math.round(milliseconds / 1000);
  return `${Math.floor(seconds / 60)}\u00a0dk ${seconds % 60}\u00a0sn`;
}
