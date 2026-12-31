# Keycloak giriş denemeleri

Bu testler yöneticinin iki adımlı girişini ve silinen hesabın e-postasının Keycloak'ın olay kaydında kalmadığını gerçek Keycloak ile dener. Kendi geçici Keycloak ve Mailpit konteynerlerini açar, bitince siler. Yereldeki Keycloak'a ve kullanıcılarına dokunmaz.

Bütün testlerle birlikte çalışmazlar, çünkü Keycloak'ın açılması yaklaşık yarım dakika sürüyor. Çalıştırmak için:

```powershell
$env:KEYCLOAK_LOGIN_TESTS = "1"; uv run pytest tests/keycloak
```

Her deneme iki realm'de çalışır. Birincisi realm dosyasından ilk kez yüklenir. İkincisi iki adımlı girişten önceki haliyle yüklenir ve `scripts/keycloak_admin.py` ile güncellenir.

CI'da `.github/workflows/keycloak-login.yml` bunları yalnızca Keycloak'ın dosyaları, betiği ya da `compose.yaml` değişince çalıştırır. Keycloak'ın yeni sürümünü almadan önce sonucuna bak.
