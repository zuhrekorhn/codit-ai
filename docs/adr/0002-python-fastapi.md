# 0002 — Backend: Python 3.12 + FastAPI

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Backend servisleri için tek bir dil seçmem gerekiyor. Projenin merkezinde AI modelleri, LiteLLM, eval araçları ve sağlayıcı SDK'ları var.

## Karar
Bütün backend servislerini Python 3.12 ve FastAPI ile yazıyorum. Paketleri `uv` ile yönetiyorum. Veritabanına SQLAlchemy ile erişiyorum, migration'ları Alembic ile yazıyorum. Kod kalitesini ruff, mypy (strict) ve pytest denetliyor.

## Sonuçlar
- Artı: Python AI araçlarının ana dili, LiteLLM'i ve sağlayıcı SDK'larını doğrudan kullanabiliyorum. Asenkron çalışma ve streaming desteği güçlü. Bildiğim bir dil.
- Eksi: İşlemciyi çok kullanan işlerde Go ya da Java kadar hızlı değil. Bu platformda yükün çoğu ağ beklemesi olduğu için bunu sorun görmedim.
