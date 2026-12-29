// Bugünkü harcamanın günlük sınırlara göre durumu.
import type { SpendingLimit, SpendingLimits } from "@codit/api-client";

import { usdText } from "@/lib/price-text";
import { timeText } from "@/lib/time-text";
import { shortUsdText } from "@/lib/usage-text";

import { Card } from "./card";
import { EditLimits } from "./edit-limits";
import { Field } from "./field";

export function DailySpending({ limits }: { limits: SpendingLimits }) {
  const { free, free_guest_spent_cost: guests, workspace_share_percent: share } = limits;
  return (
    <Card
      title="Günlük harcama"
      note={`Sağlayıcılara ödediğimiz tutar. Sayaçlar ${timeText(limits.resets_at)} itibarıyla sıfırlanır.`}
      action={<EditLimits />}
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <Gauge
          name="Genel"
          note="Üyelerin ve misafirlerin bütün cevapları. Panelde yapılan model denemeleri sayılmaz."
          limit={limits.total}
        />
        <Gauge
          name="Ücretsiz kullanım"
          note="Misafirler ve hoş geldin kredisiyle yazan üyeler. Genel harcamanın içindedir."
          limit={free}
        />
      </div>
      <dl className="grid gap-4 border-t pt-4 sm:grid-cols-2">
        <Field name="Ücretsiz harcamada misafirlerin payı">{shortUsdText(guests)}</Field>
        <Field name="Bir üyenin hoş geldin kredisiyle günlük sınırı">
          {usdText(limits.free_workspace_limit_cost)}
        </Field>
        <Field name="Bir üyenin aynı anda alabileceği cevap">{limits.max_open_answers}</Field>
        <Field name="Bir üyenin genel sınırdan günlük payı">
          {share === 100
            ? "Sınır yok"
            : `%${share} (${usdText(Math.floor((limits.total.limit_cost * share) / 100))})`}
        </Field>
      </dl>
    </Card>
  );
}

type GaugeProps = { name: string; note: string; limit: SpendingLimit };

function Gauge({ name, note, limit }: GaugeProps) {
  const { limit_cost: max, spent_cost: spent, reserved_cost: reserved } = limit;
  const used = spent + reserved;
  // Süren cevap tahmininden pahalı çıkabilir, bu yüzden harcama sınırı biraz aşabilir.
  const percent = max === 0 ? 100 : Math.min(100, Math.floor((used / max) * 100));
  const isFull = used >= max;
  return (
    <div className="flex flex-col gap-2">
      <h3 className="font-medium">{name}</h3>
      <p>
        <span className="text-2xl font-semibold tabular-nums">{shortUsdText(used)}</span>
        <span className="text-muted-foreground"> / {usdText(max)}</span>
      </p>
      <div
        role="meter"
        aria-label={`${name} sınırın dolan kısmı`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`%${percent}`}
        className="h-2 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={`h-full rounded-full ${isFull ? "bg-destructive" : "bg-primary"}`}
          style={{ width: `${percent}%` }}
        />
      </div>
      {isFull ? (
        <p className="text-destructive">Sınır doldu, bu kullanımda yeni mesaj alınmıyor.</p>
      ) : (
        <p className="text-muted-foreground">%{percent} doldu.</p>
      )}
      {reserved > 0 && (
        <p className="text-muted-foreground">
          {shortUsdText(reserved)} süren cevaplar için ayrıldı.
        </p>
      )}
      <p className="text-muted-foreground">{note}</p>
    </div>
  );
}
