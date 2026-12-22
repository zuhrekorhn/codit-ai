// Adı yazılan modelle ilgili uyarılar: katalogda var mı, çalışır mı, fiyatı değişecek mi.
import Link from "next/link";

import type { KnownModel } from "@codit/api-client";

import { PROVIDER_TEXT } from "@/lib/model-text";
import { dayText } from "@/lib/time-text";

export function KnownModelNote({ model }: { model: KnownModel }) {
  const provider = PROVIDER_TEXT[model.provider];
  return (
    <div className="flex flex-col gap-1 text-sm">
      {model.catalog_model_id && (
        <p className="text-destructive">
          Bu model katalogda zaten var.{" "}
          <Link href={`/modeller/${model.catalog_model_id}`} className="underline">
            Modelin sayfasını aç
          </Link>
        </p>
      )}
      {!model.is_supported ? (
        <p className="text-destructive">
          Platform bu modeli henüz çalıştıramıyor, bu yüzden bilgileri doldurulmadı.
        </p>
      ) : (
        <p>{provider} modeli tanındı, bilgileri aşağıya yazıldı. Kaydetmeden önce kontrol et.</p>
      )}
      {!model.is_available && (
        <p className="text-warning">
          {provider} anahtarı bu modeli açmıyor. Modeli ekleyebilirsin, ama anahtarı gelene kadar
          cevap vermez.
        </p>
      )}
      {model.is_supported && !model.price && (
        <p>Fiyatı bilinmiyor, sağlayıcının sayfasından bakıp yaz.</p>
      )}
      {model.price_changes_at && (
        <p>
          Sağlayıcı fiyatı {dayText(model.price_changes_at)} tarihinde değiştirecek. O tarih için
          modelin sayfasından yeni fiyat ekle.
        </p>
      )}
      {model.has_off_peak_price && (
        <p>Sağlayıcı bazı saatlerde indirim yapıyor. Aşağıya tam fiyat yazıldı.</p>
      )}
    </div>
  );
}
