// Kaydın tutarıyla ilgili notlar. key servisteki adıdır, anlamları sözleşmedeki CostNote'ta yazar.
// name süzgeçte, text isteğin ayrıntısında görünür.
export const COST_NOTES = [
  {
    key: "cost_unknown",
    name: "Tutarı eksik ya da bilinmeyen",
    text: "Tutarın tamamı ya da bir kısmı öğrenilemedi, gerçek tutar daha yüksek olabilir.",
  },
  {
    key: "counted_text",
    name: "Token sayısı tahmin edilen",
    text: "Sağlayıcı token sayısını göndermedi, sayı metinden tahmin edildi.",
  },
  {
    key: "hidden_thinking",
    name: "Düşünme tutarı tahmin edilen",
    text: "Cevap yarıda kaldı. Düşünmenin tutarı, modelin biten cevaplarının ortalamasıyla tahmin edildi.",
  },
  {
    key: "no_usage_reported",
    name: "Cevap gelmeden hata veren",
    text: "İstek metin gelmeden hata verdi ve sağlayıcı sayı göndermedi, tutar tahmin edildi.",
  },
  {
    key: "failed_attempt",
    name: "Yeniden denenen ya da yedeğe geçen",
    text: "İstek yeniden denendi ya da yedek modele geçti.",
  },
] as const;

// Tanınmayan yeni not olduğu gibi yazar.
export const costNoteText = (note: string) =>
  COST_NOTES.find(({ key }) => key === note)?.text ?? note;
