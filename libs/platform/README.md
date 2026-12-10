# libs/platform

Servislerin ortak altyapı kodu. Python paketinin adı `codit_platform`. `platform` adını kullanamadım, çünkü Python'un standart kütüphanesinde aynı adlı bir modül var ve import'lar karışırdı.

Buraya yalnızca bütün servislerin aynı şekilde ihtiyaç duyduğu altyapı kodu girer: log, tracing, outbox, kuyruk bağlantısı, config. İş kuralı buraya girmez.

## İçindekiler

- `codit_platform.health`: her servisin açtığı `GET /health` ucu. Kuralı `contracts/openapi/README.md` dosyasında.
- `codit_platform.config`: ortak ayarlar (`PlatformSettings`). Ayarları ortam değişkenlerinden, yerelde kökteki `.env` dosyasından da okur. Eksik ya da yanlış bir ayar varsa servis açılırken hata verir. Her servis bu sınıftan türeyen kendi ayar sınıfını yazar.
- `codit_platform.log`: JSON log. Servis açılışta `configure_logging` fonksiyonunu bir kez çağırır, bundan sonra her log satırı tek bir JSON nesnesi olur. uvicorn'un satırları da aynı biçime girer.
- `codit_platform.db`: veritabanı bağlantısı. `create_engine` servisin veritabanına bağlanan async bağlantı havuzunu kurar. `NAMING_CONVENTION` kısıtların (primary key, unique, foreign key) ad kuralıdır. Ayrıntısı aşağıda.

## Veritabanı

Servisler PostgreSQL'e SQLAlchemy ve psycopg 3 sürücüsüyle bağlanır. Adres `postgresql+psycopg://kullanici:parola@sunucu:5432/veritabani` biçiminde olur. `create_engine` başka bir sürücüyle başlayan adresi reddeder. psycopg'yi seçtim, çünkü aynı sürücü hem async hem normal çalışıyor. Uygulama async bağlanıyor, Alembic ise aynı adresle normal bağlanabiliyor.

Engine servis açılırken bir kez kurulur ve kurulurken veritabanına bağlanmaz. Bağlanmak en fazla 5 saniye beklenir. Havuz, bir bağlantıyı vermeden önce bağlantının hâlâ açık olup olmadığına bakar.

Her servis kendi `MetaData` nesnesini bu ad kuralıyla açar:

```python
from codit_platform.db import NAMING_CONVENTION
from sqlalchemy import MetaData

metadata = MetaData(naming_convention=NAMING_CONVENTION)
```

Ad kuralı olunca kısıtlara elle ad vermem gerekmiyor. Örneğin `tbl_conversations` tablosundaki `slug` sütununun UNIQUE kısıtı kendiliğinden `uq_tbl_conversations_slug` adını alır. Alembic bir kısıtı sonradan değiştirmek ya da silmek istediğinde onu bu adla bulur.

Tabloları Alembic kurar. Migration uygulama açılırken değil, ayrı bir komutla çalışır. Alembic yardımcısı ve ilk servisin `migrations/` klasörü bir sonraki adımda gelecek.

## Log kuralı

Log'a mesaj içeriği ve kişisel veri yazılmaz. Yalnızca kimlikler ve sayılar yazılır. İlk argüman sabit bir olay adıdır, değişken bilgileri `extra` ile alan olarak veririm:

```python
logger = logging.getLogger(__name__)
logger.info("message.received", extra={"conversation_id": conversation_id, "seq": 3})
```

Olay adının içine değişken koymuyorum (`f"{email} giriş yaptı"` gibi), çünkü olay adı gizlenmez. `content`, `email`, `ip`, `password`, `token` gibi adları taşıyan alanların değeri yazılmadan önce `[gizlendi]` olur. Bu liste yanlışlıkla yazılanı yakalamak içindir, kuralın yerine geçmez. Tam liste `log.py` içindeki `SENSITIVE_KEYS`'te.

uvicorn'un erişim satırı istemcinin IP adresini taşıdığı için kapalı. İstek kayıtları gateway'de (Traefik) tutulur.

Bir servis bu paketi kendi `pyproject.toml` dosyasında şöyle alır:

```toml
[project]
dependencies = ["codit-platform"]

[tool.uv.sources]
codit-platform = { workspace = true }
```
