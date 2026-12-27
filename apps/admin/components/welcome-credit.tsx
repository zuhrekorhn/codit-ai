// Yeni üyeye bir kez verilen kredinin durumu.
import type { WelcomeCredit } from "@codit/api-client";

import { creditText } from "@/lib/credit-text";
import { usdText } from "@/lib/price-text";
import { CLOSED, usageText } from "@/lib/welcome-credit";

import { Card } from "./card";
import { EditWelcomeCredit } from "./edit-welcome-credit";
import { Field } from "./field";

type Props = { setting: WelcomeCredit; dailyLimit: number | null };

export function WelcomeCreditCard({ setting, dailyLimit }: Props) {
  const { is_enabled: isEnabled, amount_millicredits: amount } = setting;
  const text = isEnabled ? usageText(setting, dailyLimit) : CLOSED;
  return (
    <Card
      title="Hoş geldin kredisi"
      note="Yeni üyeye siteye ilk geldiğinde bir kez verilir. Değişiklik, verilmiş kredileri etkilemez."
      action={<EditWelcomeCredit />}
    >
      <dl className="grid gap-4 sm:grid-cols-2">
        <Field name="Yeni üyeye">
          {isEnabled ? `${creditText(amount, setting.credits_per_usd)} veriliyor` : "Verilmiyor"}
        </Field>
        {isEnabled && <Field name="Üye başına en fazla maliyeti">{usdText(amount * 100)}</Field>}
      </dl>
      {text && <p className={isEnabled ? "text-muted-foreground" : "text-warning"}>{text}</p>}
    </Card>
  );
}
