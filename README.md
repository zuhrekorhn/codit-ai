# Codit AI Platformu

Tek arayüzden birden fazla AI modeline (Claude, GPT, Gemini, DeepSeek, fal.ai) erişim sunan, isteği iyi ve ucuz modele yönlendiren, abonelik ve kredi tabanlı AI platformu.

- Mimari: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Kullanıcının gözünden akışlar: [docs/AKISLAR.md](docs/AKISLAR.md)
- Yol haritası: [docs/ROADMAP.md](docs/ROADMAP.md)
- Güncel durum: [docs/STATUS.md](docs/STATUS.md)
- Projenin kısa özeti: [docs/PROJE_OZETI.md](docs/PROJE_OZETI.md)
- Sunucuya kurulum ve güncelleme: [docs/KURULUM.md](docs/KURULUM.md)
- Devir belgesi, bir şey bozulunca ne yapılır: [docs/DEVIR.md](docs/DEVIR.md)
- Kararlar: [docs/adr/](docs/adr/)
- Çalışma kuralları: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)

## Klasörler
- `apps/` — kullanıcı arayüzü (`web`) ve admin paneli (`admin`), Next.js
- `packages/` — arayüzlerin ortak parçaları (`ui`), ortak sunucu kodu (`bff`) ve servisleri çağıran istemci (`api-client`)
- `services/` — iş servisleri, Python + FastAPI
- `contracts/` — HTTP (OpenAPI) ve olay (JSON Schema) sözleşmeleri
- `libs/platform/` — servislerin ortak altyapı kodu
- `infra/` — docker-compose ve altyapı ayarları
- `docs/` — dokümanlar

## Geliştirme ortamı

Gerekenler: [uv](https://docs.astral.sh/uv/), Python 3.12 (uv kurar), Node.js 26 ve Docker Desktop. Docker'ın bellek ayarı ve altyapının nasıl açıldığı: [infra/README.md](infra/README.md).

```
uv sync --all-packages      # geliştirme araçlarını ve servislerin bağımlılıklarını kurar (.venv)
uv run pre-commit install   # commit öncesi kontrolleri açar
```

Bütün sistemi açmak için önce `.env.example` dosyasını `.env` adıyla kopyalayıp parolaları doldurmak gerekir ([infra/README.md](infra/README.md#ilk-kurulum)). Sonra:

```
docker compose --profile "*" up -d --build --wait   # altyapıyı ve servisleri açar
npm ci                                              # arayüzlerin paketlerini kurar
npm run dev                                         # site, http://localhost:3000
npm run dev:admin                                   # yönetim paneli, http://localhost:3002 (ayrı terminalde)
```

Arayüzün ayrıntıları ve kontrol komutları için: [apps/web/README.md](apps/web/README.md). Yönetim paneli için: [apps/admin/README.md](apps/admin/README.md).

Elle kontrol:

```
uv run pre-commit run --all-files   # bütün kontroller
uv run ruff check .                 # lint
uv run ruff format .                # biçim
uv run python scripts/mypy_all.py   # tür kontrolü, her servis ayrı
uv run pytest                       # testler
```

Commit öncesi kontroller: dosya biçimi, ruff, mypy, gitleaks (repoya anahtar girmesin), olay şemaları ve OpenAPI dosyalarının geçerliliği.
