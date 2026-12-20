// Kota ve limitler sayfasının değerlerini üç servisten okur. Sunucuda çalışır.
import type { ChatLimits, SpendingLimits, TrialSettings } from "@codit/api-client";
import { logError } from "@codit/bff/log";

import type { gatewayClient } from "./bff";

// Okunamayan değer null olur. Bir servis kapalıyken diğerlerinin değerleri yine görünür.
export type Limits = {
  spending: SpendingLimits | null;
  trial: TrialSettings | null;
  chat: ChatLimits | null;
};

export async function loadLimits(client: ReturnType<typeof gatewayClient>): Promise<Limits> {
  const [spending, trial, chat] = await Promise.all([
    dataOf(client.GET("/v1/admin/billing/spending-limits")),
    dataOf(client.GET("/v1/admin/account/trial-settings")),
    dataOf(client.GET("/v1/admin/chat/limits")),
  ]);
  return { spending, trial, chat };
}

async function dataOf<T>(
  request: Promise<{ data?: T | undefined; response: Response }>,
): Promise<T | null> {
  try {
    const { data, response } = await request;
    if (data === undefined) throw new Error(`limits: ${response.status}`);
    return data;
  } catch (error) {
    logError("limits_load_failed", error);
    return null;
  }
}
