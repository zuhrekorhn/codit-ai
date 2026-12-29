// Giriş yapmamış ziyaretçiye ne gösterileceği. Yönetici panelden değiştirir, account'ta durur.
import { logError } from "@codit/bff/log";
import { ProblemError } from "@codit/bff/problem";

import { quickClient } from "./bff";

// Üye olmadan yazma kapalıysa null. Ayar okunamazsa da null olur, ziyaretçi giriş sayfasını görür.
export async function loadGuestChat(): Promise<{ siteKey: string } | null> {
  try {
    const { data, error } = await quickClient().GET("/v1/signup-options");
    if (error) throw new ProblemError(error.code);
    if (!data.is_guest_chat_open) return null;
    const siteKey = process.env.TURNSTILE_SITE_KEY;
    // Panel "açık" derken site giriş sayfasını gösterir. Nedeni log'da görünsün.
    if (!siteKey) throw new Error("TURNSTILE_SITE_KEY is missing");
    return { siteKey };
  } catch (error) {
    logError("signup_options_load_failed", error);
    return null;
  }
}
