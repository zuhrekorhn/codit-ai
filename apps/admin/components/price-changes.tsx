// Dashboard'un üstündeki sarı kutu: sağlayıcının değiştirdiği fiyatlar ve durmuş fiyat kontrolü.
import Link from "next/link";
import { Fragment } from "react";

import { Alert } from "@codit/ui/components/alert";

import type { PriceChanges as Loaded } from "@/lib/price-changes";
import { timeText } from "@/lib/time-text";

import { PriceChangeItem } from "./price-change-item";

// Kontrol saatte bir yapılır. Bir gün yapılamadıysa arıza vardır.
const LATE_AFTER_MS = 24 * 60 * 60 * 1000;

type Props = { loaded: Loaded | null; now: Date };

export function PriceChanges({ loaded, now }: Props) {
  if (!loaded) return <Alert>Fiyat değişiklikleri okunamadı.</Alert>;
  const { changes, lastCheckedAt, unlisted } = loaded;
  const isLate =
    lastCheckedAt === null || now.getTime() - Date.parse(lastCheckedAt) > LATE_AFTER_MS;
  if (changes.length + unlisted.length === 0 && !isLate) return null;
  return (
    <section
      aria-labelledby="price-changes"
      className="flex flex-col gap-4 rounded-xl border border-warning bg-warning-muted p-5 text-sm"
    >
      <h2 id="price-changes" className="text-base font-semibold text-warning">
        Model fiyatları
      </h2>
      {isLate && (
        <p>
          {lastCheckedAt === null
            ? "Fiyatlar sağlayıcıların listesiyle henüz hiç karşılaştırılamadı."
            : `Fiyatlar ${timeText(lastCheckedAt)} tarihinden beri sağlayıcıların listesiyle karşılaştırılamıyor.`}{" "}
          Kayıtlı fiyatlar eskimiş olabilir.
        </p>
      )}
      {unlisted.length > 0 && (
        <p>
          Fiyatı sağlayıcıların listesinde bulunamayan modeller, bunları elle takip et:{" "}
          {unlisted.map(({ model_id, model_name }, index) => (
            <Fragment key={model_id}>
              {index > 0 && ", "}
              <Link href={`/modeller/${model_id}`} className="underline underline-offset-2">
                {model_name}
              </Link>
            </Fragment>
          ))}
        </p>
      )}
      {changes.length > 0 && (
        <ul role="list" className="flex flex-col divide-y divide-warning/30">
          {changes.map((change) => (
            // Sürüm değişince eski hata yazısı kalmasın.
            <PriceChangeItem key={`${change.id} ${change.version}`} change={change} />
          ))}
        </ul>
      )}
    </section>
  );
}
