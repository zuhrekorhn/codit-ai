# 0004 — Kimlik: Keycloak, gateway: Traefik

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Kayıt, giriş, şifre sıfırlama, roller (kullanıcı, admin, içerik denetçisi) ve ileride kurumsal SSO gerekiyor. Tüm dış trafiğin tek kapıdan girmesi gerekiyor.

## Karar
- Kimlik: kendi sunucumuzda Keycloak. Servisler kimlik doğrulama yazmaz, sadece JWT doğrular.
- Gateway: Traefik. Yönlendirme, TLS, JWT doğrulama ve hız sınırı burada.

## Sonuçlar
- Artı: güvenlik açısından en riskli kod (kimlik) sıfırdan yazılmıyor; SSO'ya hazır; Traefik Docker ile kendiliğinden çalışır.
- Eksi: Keycloak'ın arayüzü ve ayarları öğrenme gerektirir; ayrı bir bileşen olarak işletilmesi gerekir.
