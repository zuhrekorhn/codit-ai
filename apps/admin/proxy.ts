// Next bunu her sayfadan önce çalıştırır: token'ı yeniler ve güvenlik başlığını ekler.
import { createProxy } from "@codit/bff/proxy";

import { config as settings, getSession, refreshLogin } from "@/lib/bff";

export const proxy = createProxy({
  config: settings,
  getSession,
  refreshLogin,
  // Görsel modelinin denemesi sayfaya tarayıcının kendi ürettiği blob: adresiyle gelir (data: değil).
  images: "blob:",
});

// Next bu satırı derlerken okur, bu yüzden packages/bff'ten alınamaz.
export const config = { matcher: "/((?!_next/|auth/|health$|favicon.ico).*)" };
