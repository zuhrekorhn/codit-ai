# libs/platform

Servislerin ortak altyapı kodu. Python paketinin adı `codit_platform`. `platform` adını kullanamadım, çünkü Python'un standart kütüphanesinde aynı adlı bir modül var ve import'lar karışırdı.

Buraya yalnızca bütün servislerin aynı şekilde ihtiyaç duyduğu altyapı kodu girer: log, tracing, outbox, kuyruk bağlantısı, config. İş kuralı buraya girmez.

## İçindekiler

- `codit_platform.health`: her servisin açtığı `GET /health` ucu. Kuralı `contracts/openapi/README.md` dosyasında.

Bir servis bu paketi kendi `pyproject.toml` dosyasında şöyle alır:

```toml
[project]
dependencies = ["codit-platform"]

[tool.uv.sources]
codit-platform = { workspace = true }
```
