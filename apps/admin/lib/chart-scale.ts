// Grafiğin dikey ekseni ve gün yazıları.

// Eksende yazacak tutarlar, 0'dan en büyüğe. Aralıkları 1, 2 ya da 5 ile başlayan yuvarlak sayılardır.
export function axisTicks(highest: number): number[] {
  if (highest <= 0) return [0];
  const rough = highest / 3;
  const power = 10 ** Math.floor(Math.log10(rough));
  // Tutarlar tam sayı, aralık 1'den küçük olamaz.
  const step = Math.max(1, [1, 2, 5, 10].find((size) => size * power >= rough)! * power);
  return Array.from({ length: Math.ceil(highest / step) + 1 }, (_, index) => index * step);
}

// Altına tarih yazılacak günlerin sırası. İlk ve son gün hep yazılır, arası eşit bölünür.
export function labeledDays(count: number, most = 5): number[] {
  const shown = Math.min(count, most);
  if (shown < 2) return [0];
  return Array.from({ length: shown }, (_, index) =>
    Math.round((index * (count - 1)) / (shown - 1)),
  );
}
