"use client";
// Kredi oranının "Değiştir" düğmesi ve penceresi. Yeni sayılar kaydetmeden önce görünür.
import { useRef, useState } from "react";

import type { WelcomeCredit } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { rateText, RATES, readRate, saveCreditRate } from "@/lib/credit-rate";
import { creditText } from "@/lib/credit-text";
import { usdText } from "@/lib/price-text";
import { readWelcomeCredit } from "@/lib/welcome-credit";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { SelectField } from "./text-field";

export function EditCreditRate() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır. Hoş geldin kredisi, oranı da taşır ve örnek olarak gösterilir.
  const [current, setCurrent] = useState<WelcomeCredit | null>(null);

  async function open() {
    if (isReading) return;
    setIsReading(true);
    const setting = await readWelcomeCredit();
    setIsReading(false);
    setHasFailed(setting === null);
    setCurrent(setting);
  }

  return (
    <>
      <div className="flex flex-col items-end gap-1">
        <Button
          ref={openerRef}
          variant="outline"
          aria-disabled={isReading}
          onClick={() => void open()}
        >
          {isReading ? "Okunuyor…" : "Oranı değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Oran okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Kredi oranını değiştir"
          description="Yalnızca ekrandaki kredi sayıları değişir. Üyeye daha çok kullanım vermek istiyorsan oranı değil, verilen kredi miktarını artır."
          submitText="Kaydet"
          read={readRate}
          send={saveCreditRate}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => <Fields current={current} errors={errors} />}
        </OperationDialog>
      )}
    </>
  );
}

function Fields({ current, errors }: { current: WelcomeCredit; errors: FieldErrors }) {
  const { credits_per_usd: old, amount_millicredits: welcome } = current;
  const [next, setNext] = useState<number>(old);
  const cost = usdText(welcome * 100);
  return (
    <>
      <SelectField
        name="rate"
        label="Yeni oran"
        value={String(next)}
        onChange={(event) => setNext(Number(event.target.value))}
        error={errors.rate}
      >
        {RATES.map((rate) => (
          <option key={rate} value={String(rate)}>
            {rateText(rate)}
          </option>
        ))}
      </SelectField>
      <table className="w-full text-left text-sm">
        <thead className="text-muted-foreground">
          <tr className="[&>th]:py-1.5 [&>th]:pr-3 [&>th]:font-medium">
            <th scope="col">Örnek</th>
            <th scope="col">Şimdi</th>
            <th scope="col">Yeni</th>
          </tr>
        </thead>
        <tbody className="divide-y border-y [&_td]:py-1.5 [&_td]:pr-3 [&_th]:py-1.5 [&_th]:pr-3 [&_th]:font-normal">
          <tr>
            <th scope="row">Hoş geldin kredisi</th>
            <td>{creditText(welcome, old)}</td>
            <td className="font-medium">{creditText(welcome, next)}</td>
          </tr>
          <tr>
            <th scope="row">Bunun bize en fazla maliyeti</th>
            <td>{cost}</td>
            <td>{cost}</td>
          </tr>
          <tr>
            <th scope="row">Üyenin yapabileceği iş</th>
            <td>Aynı</td>
            <td>Aynı</td>
          </tr>
        </tbody>
      </table>
      <div role="status" className="text-sm text-warning empty:hidden">
        {next < old && (
          <p>
            Üyeler ekranda daha az kredi görecek. Kredilerinin değeri aynı kalır, ama kredisi
            silindi sanan olabilir.
          </p>
        )}
      </div>
    </>
  );
}
