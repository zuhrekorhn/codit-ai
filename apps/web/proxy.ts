// Next bunu her sayfadan önce çalıştırır: token'ı yeniler ve güvenlik başlığını ekler.
import { createProxy } from "@codit/bff/proxy";

import { config as settings, getSession, refreshLogin } from "@/lib/bff";

export const proxy = createProxy({
  config: settings,
  getSession,
  refreshLogin,
  // Misafirin bot denetimi (Cloudflare Turnstile) kendi kutusunu bu adresten açar.
  frames: "https://challenges.cloudflare.com",
  // Eklenen görselin yüklenmeden önceki önizlemesi.
  images: "blob:",
});

// Next bu satırı derlerken okur, bu yüzden packages/bff'ten alınamaz.
export const config = { matcher: "/((?!_next/|auth/|health$|favicon.ico).*)" };
