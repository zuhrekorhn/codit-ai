// Giriş yapmamış ziyaretçiye ne gösterileceği. Yönetici panelden değiştirir, account'ta durur.
import { logError } from "@codit/bff/log";
import { ProblemError } from "@codit/bff/problem";

import { quickClient } from "./bff";

export type SignupOptions = {
  // Üye olmadan yazma kapalıysa null.
  guestChat: { siteKey: string } | null;
  // Üye olunabilen e-posta alan adları. Üyelik herkese açıksa boştur.
  domains: string[];
};

// Ayar okunamazsa ziyaretçi giriş sayfasını görür. Üyelik kuralını yine account uygular.
export async function loadSignupOptions(): Promise<SignupOptions> {
  try {
    const { data, error } = await quickClient().GET("/v1/signup-options");
    if (error) throw new ProblemError(error.code);
    return {
      guestChat: data.is_guest_chat_open ? guestChat() : null,
      domains: data.signup_domains,
    };
  } catch (error) {
    logError("signup_options_load_failed", error);
    return { guestChat: null, domains: [] };
  }
}

function guestChat() {
  const siteKey = process.env.TURNSTILE_SITE_KEY;
  if (siteKey) return { siteKey };
  // Panel "açık" derken site giriş sayfasını gösterir. Nedeni log'da görünsün.
  logError("guest_chat_not_ready", new Error("TURNSTILE_SITE_KEY is missing"));
  return null;
}
