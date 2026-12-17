// Formlara yazılan token sayısını okur ve ekrana yazar.
const MAX_TOKENS = 2 ** 31 - 1; // sözleşmedeki alanın veritabanı sınırı
const NUMBER = new Intl.NumberFormat("tr");

export const NOT_A_TOKEN_COUNT = "Tam sayı yaz, örneğin 128.000.";

// "128000" ve "128.000" kabul edilir. Nokta yalnızca binlikleri ayırabilir.
export function tokenCount(value: FormDataEntryValue | null) {
  const text = String(value ?? "").trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(text)) return undefined;
  const count = Number(text.replaceAll(".", ""));
  return count >= 1 && count <= MAX_TOKENS ? count : undefined;
}

export const tokenCountText = (count: number) => NUMBER.format(count);
