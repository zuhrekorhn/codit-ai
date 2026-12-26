// Modelin düşünme ortalamasının altındaki açıklama (contracts/openapi/model.yaml, ThinkingAverage).
import type { AdminModel } from "@codit/api-client";

const NUMBER = new Intl.NumberFormat("tr");

export function thinkingNote(thinking: NonNullable<AdminModel["thinking"]>): string {
  const count = NUMBER.format(thinking.answer_count);
  if (thinking.average_tokens !== null) {
    return `Ortalama ${count} cevaptan hesaplandı. Yarıda kalan cevabın düşünme tutarı bununla tahmin edilir.`;
  }
  const soFar =
    thinking.answer_count === 0
      ? "Ortalama için 20 cevap gerekiyor, henüz hiç cevap sayılmadı."
      : `Ortalama için 20 cevap gerekiyor, şimdiye kadar ${count} cevap sayıldı.`;
  const result =
    "O zamana kadar yarıda kalan cevabın düşünme tutarı kayıtlarda bilinmiyor olarak görünür. Beklemek istemezsen bu modelle bir soru seti çalıştırabilirsin.";
  const silent =
    "Model sohbette kullanıldığı halde sayı artmıyorsa sağlayıcı düşünme sayısını göndermiyor olabilir.";
  return thinking.answer_count === 0 ? `${soFar} ${result} ${silent}` : `${soFar} ${result}`;
}
