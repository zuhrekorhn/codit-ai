"use client";
// Listeden dolan fiyat ve kontrolü. Yanlış fiyat maliyeti de kullanılan krediyi de yanlış hesaplatır,
// bu yüzden iki kaynak aynı fiyatı yazmıyorsa admin'in resmi sayfaya bakması istenir.
import { useEffect, useState } from "react";

import type { KnownModel, PriceAmounts } from "@codit/api-client";

import { FIELD_TEXT, PRICE_PAGES } from "@/lib/field-text";
import {
  type FieldErrors,
  type NewModelKind,
  PRICE_CHECKED,
  PRICE_FILLED,
  PRICE_WAITING,
} from "@/lib/model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";
import type { PriceFieldName } from "@/lib/price-form";
import { usdText } from "@/lib/price-text";
import { differentFields, readSecondPrice, type SecondPrice } from "@/lib/second-price";
import { tokenCountText } from "@/lib/token-count";

import { PriceFields } from "./price-fields";

type Props = {
  model: KnownModel;
  listed: PriceAmounts;
  kind: NewModelKind;
  errors: FieldErrors;
};

export function FilledPrice({ model, listed, kind, errors }: Props) {
  const [price, setPrice] = useState<PriceAmounts | undefined>(listed);
  const [second, setSecond] = useState<SecondPrice | null>(null);
  const name = model.gateway_model_name;

  useEffect(() => {
    let isCurrent = true;
    void readSecondPrice(name, kind).then((read) => isCurrent && setSecond(read));
    return () => {
      isCurrent = false;
    };
  }, [name, kind]);

  return (
    <>
      <PriceFields errors={errors} kind={kind} current={listed} onRead={setPrice} />
      <div role="status" className="flex flex-col gap-3 border-t pt-4 text-sm">
        <Check {...{ model, listed, price, second }} error={errors[PRICE_CHECKED]} />
      </div>
    </>
  );
}

type CheckProps = {
  model: KnownModel;
  listed: PriceAmounts;
  // Formda şu an yazan fiyat. Alanlardan biri geçersizse boş.
  price: PriceAmounts | undefined;
  second: SecondPrice | null;
  error?: string;
};

function Check({ model, listed, price, second, error }: CheckProps) {
  if (second === null) {
    return (
      <>
        <input type="hidden" name={PRICE_FILLED} value={PRICE_WAITING} />
        <p className="text-muted-foreground">Fiyat ikinci kaynakla karşılaştırılıyor…</p>
        {error && <ErrorText text={error} />}
      </>
    );
  }
  const other = second.status === "ready" ? second.price : null;
  const different = other && differentFields(listed, other);
  const isChanged = !price || differentFields(price, listed).length > 0;
  if (different?.length === 0 && !isChanged) {
    return <p>Fiyat iki kaynakta aynı (LiteLLM ve OpenRouter). Ayrıca kontrol etmen gerekmiyor.</p>;
  }
  return (
    <>
      <input type="hidden" name={PRICE_FILLED} value="on" />
      {other && different && different.length > 0 ? (
        <Differences fields={different} listed={listed} other={other} />
      ) : (
        <p>{reasonOf(second, isChanged)}</p>
      )}
      <PageCheck provider={model.provider} error={error} />
    </>
  );
}

function reasonOf(second: SecondPrice, isChanged: boolean) {
  if (second.status === "failed") return "İkinci kaynağa (OpenRouter) şu an ulaşılamıyor.";
  if (!second.price) return "Bu modelin fiyatı ikinci kaynakta (OpenRouter) yok.";
  return isChanged ? "Fiyatı değiştirdin, iki kaynakta yazandan farklı." : "";
}

type DifferencesProps = { fields: PriceFieldName[]; listed: PriceAmounts; other: PriceAmounts };

function Differences({ fields, listed, other }: DifferencesProps) {
  return (
    <>
      <p className="font-medium text-warning">İki kaynak aynı fiyatı yazmıyor.</p>
      <table className="w-full max-w-lg text-right tabular-nums">
        <thead className="text-muted-foreground">
          <tr className="[&>th]:pb-1 [&>th]:pl-4 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:first-child]:text-left">
            <th scope="col">Ücret</th>
            <th scope="col">LiteLLM</th>
            <th scope="col">OpenRouter</th>
          </tr>
        </thead>
        <tbody className="divide-y border-t">
          {fields.map((field) => (
            <tr key={field} className="[&>td]:py-1.5 [&>td]:pl-4">
              <th scope="row" className="py-1.5 text-left font-normal">
                {FIELD_TEXT[field].label}
              </th>
              <td>{amountText(field, listed[field])}</td>
              <td>{amountText(field, other[field])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function amountText(field: PriceFieldName, amount: number | null | undefined) {
  if (amount == null) return "yok";
  return field === "long_above_tokens" ? `${tokenCountText(amount)} token` : usdText(amount);
}

function PageCheck({ provider, error }: { provider: KnownModel["provider"]; error?: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          name={PRICE_CHECKED}
          aria-invalid={error ? true : undefined}
          aria-describedby={`${PRICE_CHECKED}-aciklama`}
          className="size-4 accent-primary"
        />
        Fiyatı resmi sayfayla karşılaştırdım
      </label>
      <p id={`${PRICE_CHECKED}-aciklama`} className="text-muted-foreground">
        Yukarıdaki alanlarda LiteLLM&apos;in fiyatı yazıyor. Yanlışsa düzelt.{" "}
        <a href={PRICE_PAGES[provider]} target="_blank" rel="noreferrer" className="underline">
          {PROVIDER_TEXT[provider]} fiyat sayfasını aç
        </a>
      </p>
      {error && <ErrorText text={error} />}
    </div>
  );
}

const ErrorText = ({ text }: { text: string }) => (
  <p data-error className="text-destructive">
    {text}
  </p>
);
