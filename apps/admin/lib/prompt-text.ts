// Sistem promptu ekranlarının ortak parçaları. Sunucuda da tarayıcıda da çalışır.
export const PROMPTS_HREF = "/sistem-promptlari";

// Servisin tahminiyle aynı sayım: 10 + UTF-8 bayt sayısının yarısı, yukarı yuvarlanır. Servis
// kaydetmeden önce \r\n'i \n yapıyor, burada da öyle sayılır. Aynı örnekler servisin testinde de
// var (services/model/tests/test_system_prompt.py).
export function promptTokens(text: string) {
  const bytes = new TextEncoder().encode(text.replaceAll("\r\n", "\n").replaceAll("\r", "\n"));
  return 10 + Math.ceil(bytes.length / 2);
}

const NUMBER = new Intl.NumberFormat("tr");

// Örneğin "120 / 500 token". Pay aşılınca kalan yerine aşan miktar yazılır.
export function budgetText(tokens: number, maxTokens: number) {
  const used = `${NUMBER.format(tokens)} / ${NUMBER.format(maxTokens)} token`;
  if (tokens <= maxTokens) return used;
  return `${used}, ${NUMBER.format(tokens - maxTokens)} token fazla`;
}
