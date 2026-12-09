# HTTP sözleşmeleri (OpenAPI)

Servislerin HTTP uçlarının sözleşmeleri. Her servis kendi dosyasında tanımlanır (`account.yaml`, `chat.yaml`…). Bütün servislerde aynı olan parçalar [common.yaml](common.yaml) içindedir; servis dosyaları bunları `$ref` ile kullanır. Kod değişmeden önce burası güncellenir.

Biçim: OpenAPI 3.1. Kod içindeki isimler İngilizce, açıklamalar Türkçe.

## 1. Hata biçimi

Bütün servisler hatayı aynı biçimde döner: **Problem Details** standardı (RFC 9457), içerik türü `application/problem+json`.

```json
{
  "type": "/problems/insufficient-credit",
  "title": "Insufficient credit",
  "status": 402,
  "code": "insufficient_credit",
  "detail": "Available credit 12 is less than the estimated 30.",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"
}
```

| Alan | Zorunlu | Açıklama |
| --- | --- | --- |
| `type` | evet | Hata türünün sabit adı, göreli adres biçiminde (`/problems/insufficient-credit`). Bir hata türü için hep aynıdır. |
| `title` | evet | Hata türünün kısa adı, İngilizce. Geliştirici içindir. |
| `status` | evet | HTTP durum kodu (cevabın kendi durum koduyla aynı). |
| `code` | evet | Makinenin okuyacağı sabit kod, `snake_case`. Arayüz kullanıcıya göstereceği Türkçe metni bu koda göre seçer. Bir kod yayınlandıktan sonra anlamı değişmez. |
| `detail` | hayır | Bu olaya özel açıklama, İngilizce. Kullanıcıya gösterilmez, log ve hata ayıklama içindir. |
| `trace_id` | evet | İsteğin izleme kimliği. Kullanıcı destek istediğinde bu numarayla isteğin bütün yolu Grafana'da bulunur. |
| `errors` | hayır | Yalnızca doğrulama hatalarında (422): hangi alanın neden geçersiz olduğu listesi. |

Kurallar:

- Kullanıcıya gösterilecek metin sunucudan gelmez; arayüz `code`'a göre kendi Türkçe metnini gösterir. Böylece metinler tek yerde durur ve ileride başka dil eklenebilir.
- Hata cevabında mesaj içeriği, kişisel veri, SQL ya da iç sistem ayrıntısı (stack trace) yer almaz.
- Bilinmeyen bir hata `500` + `code: internal_error` döner; ayrıntı yalnızca log'a yazılır.

Doğrulama hatası örneği (422):

```json
{
  "type": "/problems/validation",
  "title": "Validation failed",
  "status": 422,
  "code": "validation_failed",
  "trace_id": "…",
  "errors": [
    { "field": "content", "code": "too_long", "detail": "Must be at most 32000 characters." }
  ]
}
```

### HTTP durum kodları

| Durum | Ne zaman | Örnek `code` |
| --- | --- | --- |
| 400 | İstek okunamıyor (bozuk JSON) | `bad_request` |
| 401 | Giriş yapılmamış ya da token geçersiz | `unauthenticated` |
| 402 | Kredi yetmiyor | `insufficient_credit` |
| 403 | Giriş yapılmış ama yetki yok (ör. başkasının sohbeti, planda olmayan özellik) | `forbidden`, `feature_not_in_plan` |
| 404 | Kaynak yok ya da kullanıcı onu görmeye yetkili değil | `not_found` |
| 409 | Kaynağın durumu buna izin vermiyor (ör. bitmiş cevabı durdurmak) | `conflict` |
| 422 | Alanlar kurala uymuyor | `validation_failed` |
| 429 | Hız sınırı ya da deneme hakkı doldu | `rate_limited`, `trial_exhausted` |
| 500 | Beklenmeyen hata | `internal_error` |
| 503 | Bağımlı bir servis ya da sağlayıcı geçici olarak yok | `service_unavailable` |

Başkasının sohbeti istendiğinde `403` değil `404` döner: kaynağın var olduğu bile söylenmez.

Hata kodlarının tam listesi her servisin kendi dosyasında, o servisin döndürebileceği kodlarla yazılır.

## 2. Kimlik doğrulama

Sırada (#9).

## 3. Tekrarlanan istek (idempotency)

Sırada (#9).

## 4. Sayfalama

Sırada (#9).

## 5. Servisler arası kimlik

Sırada (#9).

## 6. İzleme ve sürümleme

Sırada (#9).
