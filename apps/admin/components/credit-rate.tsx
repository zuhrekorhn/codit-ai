// 1 doların kaç kredi olduğu.
import type { CreditsPerUsd } from "@codit/api-client";

import { rateText } from "@/lib/credit-rate";

import { Card } from "./card";
import { EditCreditRate } from "./edit-credit-rate";
import { Field } from "./field";

export function CreditRateCard({ rate }: { rate: CreditsPerUsd }) {
  return (
    <Card
      title="Kredi oranı"
      note="Kredinin sitede ve panelde hangi sayıyla göründüğünü belirler. Üyelerin yapabileceği iş ve bizim maliyetimiz değişmez."
      action={<EditCreditRate />}
    >
      <dl>
        <Field name="1 dolarlık kullanım">{rateText(rate)}</Field>
      </dl>
    </Card>
  );
}
