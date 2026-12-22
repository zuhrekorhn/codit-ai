// Sistem promptu ekranlarının ortak parçaları. Sunucuda da tarayıcıda da çalışır.
export const PROMPTS_HREF = "/sistem-promptlari";
// Sürüm değişmez. Düzenlemek, onun metninden başlayan yeni bir sürüm yazmaktır.
export const editHref = (version: string) => `${PROMPTS_HREF}/yeni?kaynak=${version}`;

// Servisin tahminiyle aynı sayım: 10 + UTF-8 bayt sayısının yarısı, yukarı yuvarlanır. Servis
// kaydetmeden önce \r\n'i \n yapıyor, burada da öyle sayılır. Aynı örnekler servisin testinde de
// var (services/model/tests/test_system_prompt.py).
export function promptTokens(text: string) {
  const bytes = new TextEncoder().encode(text.replaceAll("\r\n", "\n").replaceAll("\r", "\n"));
  return 10 + Math.ceil(bytes.length / 2);
}

export const NO_SEARCH =
  "Arama bölümü boş. Bu sürüm yayındayken hiçbir model internette arama yapmaz.";

export const NO_IMAGE =
  "Görsel bölümü boş. Bu sürüm yayındayken görsel yalnızca “+” menüsünden istenebilir.";

// Bölümlerin sığması gereken token payları.
export type PromptLimits = { text: number; search: number; image: number };

// Arama bölümünde bugünün tarihinin yazılacağı yer. Servis onu yazılışı en uzun tarihle sayar,
// böylece gerçek tarih girince pay aşılmaz.
export const DATE_PLACEHOLDER = "{tarih}";
const LONGEST_DATE = "30 Ağustos 2028 Çarşamba";

export const searchTokens = (text: string) =>
  promptTokens(text.replaceAll(DATE_PLACEHOLDER, LONGEST_DATE));

const NUMBER = new Intl.NumberFormat("tr");

// Örneğin "120 / 500 token". Pay aşılınca kalan yerine aşan miktar yazılır.
export function budgetText(tokens: number, maxTokens: number) {
  const used = `${NUMBER.format(tokens)} / ${NUMBER.format(maxTokens)} token`;
  if (tokens <= maxTokens) return used;
  return `${used}, ${NUMBER.format(tokens - maxTokens)} token fazla`;
}
