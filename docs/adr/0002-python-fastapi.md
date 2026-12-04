# 0002 — Backend: Python 3.12 + FastAPI

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Backend servisleri için tek bir dil seçilmeli. Projenin merkezinde AI modelleri, LiteLLM, eval araçları ve sağlayıcı SDK'ları var.

## Karar
Tüm backend servisleri Python 3.12 + FastAPI ile yazılır. Paket yönetimi `uv`. Veritabanı erişimi SQLAlchemy, migration Alembic. Kalite: ruff, mypy (strict), pytest.

## Sonuçlar
- Artı: AI ekosisteminin ana dili; LiteLLM ve sağlayıcı SDK'ları doğrudan kullanılabilir; asenkron çalışma ve streaming güçlü; geliştiricinin bildiği dil.
- Eksi: CPU yoğun işlerde Go/Java kadar hızlı değil; bu platformda yükün çoğu ağ beklemesi olduğu için sorun değil.
