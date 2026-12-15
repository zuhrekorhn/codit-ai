// Tarayıcıya sayfanın neyi yükleyip çalıştırabileceğini söyler (Content-Security-Policy).
// Sayfaya yabancı bir JavaScript sızsa bile o isteğin nonce'unu bilmediği için çalışmaz.
import type { Config } from "./config";

// frames: sayfanın içinde açılabilecek yabancı adres, ör. bot denetiminin kutusu.
export function contentSecurityPolicy(config: Config, frames?: string) {
  // Nonce her istekte yeniden üretilen rastgele bir değerdir, Next onu kendi betiklerine yazar.
  const nonce = btoa(crypto.randomUUID());
  // React geliştirme modunda hataları gösterirken eval kullanıyor, canlıda kullanmıyor.
  const devOnly = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
  return [
    // Aşağıda adı geçmeyen her şey (görsel, yazı tipi, istek) yalnızca bizim adresimizden gelir.
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${devOnly}`,
    // Pencereler açılırken sayfaya nonce'suz stil ekliyor, tablolar da hizayı style ile veriyor.
    "style-src 'self' 'unsafe-inline'",
    ...(frames ? [`frame-src ${frames}`] : []),
    "object-src 'none'",
    "base-uri 'self'",
    // Hesap silme formu parola için Keycloak'a yönlenebilir, tarayıcı kuralı orada da uygular.
    `form-action 'self' ${config.issuer().origin}`,
    // Sayfamız başka bir sitenin içinde açılamaz.
    "frame-ancestors 'none'",
  ].join("; ");
}
