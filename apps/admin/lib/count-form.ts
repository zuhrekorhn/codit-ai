// Formlardaki tam sayı alanlarını okur.

export const rangeOf = (min: number, max: number) =>
  `${min} ile ${max.toLocaleString("tr")} arasında bir tam sayı`;

// "2.000" iki bindir. "1,5" ve "2.5" kabul edilmez. Aralığın dışındaki sayı null döner.
export function countIn(text: string, min: number, max: number): number | null {
  const typed = text.trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(typed)) return null;
  const count = Number(typed.replaceAll(".", ""));
  return count >= min && count <= max ? count : null;
}
