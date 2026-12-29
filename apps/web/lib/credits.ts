// Çalışma alanının kredisi ve kredi yüzünden geri dönen mesajın hangi uyarıyı göstereceği.
import { creditsOf } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import { logError } from "@codit/bff/log";

// Tutarlar milikredidir. rate, 1 doların kaç kredi olduğudur ve bakiyeyle birlikte gelir. Sayfadaki
// bütün kredi yazıları bu orandan hesaplanır.
export type Credits = { available: number; reserved: number; rate: number };

const TIMEOUT_MS = 10_000;

// Okunamazsa null.
export async function loadCredits(workspaceId: string): Promise<Credits | null> {
  try {
    const { data, response } = await browserClient().GET("/v1/workspaces/{workspace_id}/credits", {
      params: { path: { workspace_id: workspaceId } },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!data) throw new Error(`credits: ${response.status}`);
    return {
      available: data.available_millicredits,
      reserved: data.reserved_millicredits,
      rate: data.credits_per_usd,
    };
  } catch (error) {
    logError("credits_load_failed", error);
    return null;
  }
}

// Aşağı yuvarlanır, kullanıcıya elinde olmayan kredi gösterilmez.
export function creditsText(millicredits: number, rate: number) {
  return `${Math.floor(creditsOf(millicredits, rate)).toLocaleString("tr-TR")} kredi`;
}

const SPENDING_CODES = [
  "insufficient_credit",
  "free_workspace_limit_reached",
  "free_message_too_expensive",
  "free_daily_limit_reached",
  "daily_spending_limit_reached",
  "spending_capacity_busy",
  "too_many_open_answers",
  "workspace_share_reached",
  "answer_over_workspace_share",
];

// Mesaj kredi ya da günlük harcama sınırı yüzünden geri döndü.
export function isSpendingCode(code: string | undefined): code is string {
  return code !== undefined && SPENDING_CODES.includes(code);
}
