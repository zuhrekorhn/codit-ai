// Adı yazılan modelle ilgili uyarılar: katalogda var mı, çalışır mı, fiyatı değişecek mi.
import Link from "next/link";

import type { KnownModel } from "@codit/api-client";

import { dayText as closingDay } from "@/lib/date-range";
import { SIZES_FIRST } from "@/lib/field-text";
import { isClosed } from "@/lib/known-model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";
import { dayText } from "@/lib/time-text";

// isConnected: sağlayıcının anahtarı girilmiş.
type Props = { model: KnownModel; isConnected: boolean };

export function KnownModelNote({ model, isConnected }: Props) {
  const provider = PROVIDER_TEXT[model.provider];
  if (isClosed(model)) return <ClosingText model={model} />;
  if (!isConnected) {
    return (
      <p className="text-sm text-destructive">
        {provider} henüz bağlı değil. Bu modeli eklemek için önce sağlayıcının anahtarını gir.
      </p>
    );
  }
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
        <p>
          {provider} {model.kind === "image" ? "görsel" : "metin"} modeli tanındı, bilgileri aşağıya
          yazıldı. Kaydetmeden önce kontrol et. {model.kind === "image" && SIZES_FIRST}
        </p>
      )}
      {isConnected && !model.is_available && (
        <p className="text-warning">
          {provider} hesabımızın bu modele erişimi yok, eklesen de cevap vermez.
        </p>
      )}
      {model.closes_at && <ClosingText model={model} />}
      {model.is_supported && !model.price && (
        <p>Fiyatı bilinmiyor, sağlayıcının sayfasından bakıp yaz.</p>
      )}
      {model.price_changes_at && (
        <p>
          Sağlayıcı fiyatı {dayText(model.price_changes_at)} tarihinde değiştirecek. Yeni fiyat o
          gün kendiliğinden gelir, Dashboard&apos;da görürsün.
        </p>
      )}
      {model.has_off_peak_price && (
        <p>Sağlayıcı bazı saatlerde indirim yapıyor. Aşağıya tam fiyat yazıldı.</p>
      )}
    </div>
  );
}

// Kapanmış ya da kapanacağı duyurulmuş model.
function ClosingText({ model }: { model: KnownModel }) {
  const provider = PROVIDER_TEXT[model.provider];
  const day = model.closes_at && closingDay(model.closes_at);
  if (isClosed(model)) {
    return (
      <p className="text-sm text-destructive">
        {provider} bu modeli {day} tarihinde kapattı, artık cevap vermez.
        {model.successor && ` Yerine ${model.successor} modelini öneriyor.`}
      </p>
    );
  }
  return (
    <p className="text-warning">
      {provider} bu modeli {day} tarihinde kapatacak.
      {model.successor && ` Yerine ${model.successor} modelini öneriyor.`}
    </p>
  );
}
