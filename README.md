# Codit AI Platformu

Tek arayüzden birden fazla AI modeline (Claude, GPT, Gemini, DeepSeek, fal.ai) erişim sunan, isteği iyi ve ucuz modele yönlendiren, abonelik ve kredi tabanlı AI platformu.

- Mimari: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Yol haritası: [docs/ROADMAP.md](docs/ROADMAP.md)
- Güncel durum: [docs/STATUS.md](docs/STATUS.md)
- Kararlar: [docs/adr/](docs/adr/)
- Çalışma kuralları: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)

## Klasörler
- `apps/` — kullanıcı arayüzü (`web`) ve admin paneli (`admin`), Next.js
- `services/` — iş servisleri, Python + FastAPI
- `contracts/` — HTTP (OpenAPI) ve olay (JSON Schema) sözleşmeleri
- `libs/platform/` — servislerin ortak altyapı kodu
- `infra/` — docker-compose ve altyapı ayarları
- `docs/` — dokümanlar
