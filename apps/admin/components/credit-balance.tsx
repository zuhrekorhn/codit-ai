// Üyenin şu an kullanabileceği kredi.
import type { CreditBalance as Balance } from "@codit/api-client";

import { creditText } from "@/lib/credit-text";
import { usdText } from "@/lib/price-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { Field } from "./field";

export function CreditBalance({ balance }: { balance: Balance }) {
  const { available_millicredits: available, reserved_millicredits: reserved } = balance;
  const rate = balance.credits_per_usd;
  const expiry = balance.next_expiry;
  return (
    <Card title="Kalan kredi" note={`1 kredi bize en fazla ${usdText(1e8 / rate)} harcatır.`}>
      <p className="text-2xl font-semibold tabular-nums">{creditText(available, rate)}</p>
      <dl className="grid gap-4 sm:grid-cols-2">
        <Field name="Süren cevaplar için ayrılan">{creditText(reserved, rate)}</Field>
        <Field name="Süresi ilk dolacak">
          {expiry
            ? `${creditText(expiry.amount_millicredits, rate)}, ${timeText(expiry.expires_at)}`
            : "Süreli kredisi yok"}
        </Field>
      </dl>
    </Card>
  );
}
