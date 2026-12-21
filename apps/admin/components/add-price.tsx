"use client";
// Modele yeni fiyat ekleme formu. Eski fiyat değişmez, yenisi onun yerine geçer.
import { useRouter } from "next/navigation";
import { useState } from "react";

import type { AdminModel } from "@codit/api-client";

import { IMAGE_PRICE_NOTE, TOKEN_PRICE_NOTE } from "@/lib/field-text";
import { type NewPrice, readNewPrice } from "@/lib/price-form";
import { addPrice } from "@/lib/save-model";

import { Card } from "./card";
import { ModelForm } from "./model-form";
import { PriceFields } from "./price-fields";
import { TextField } from "./text-field";

export function AddPrice({ model }: { model: AdminModel }) {
  const router = useRouter();
  const modelPage = `/modeller/${model.id}`;
  const isImage = model.kind === "image";

  async function save(price: NewPrice) {
    const failed = await addPrice(model.id, price);
    if (failed) return failed;
    router.push(modelPage);
    router.refresh();
    return null;
  }

  return (
    <ModelForm
      read={readNewPrice}
      save={save}
      submit={{ text: "Fiyatı ekle", busy: "Ekleniyor…" }}
      cancelHref={modelPage}
    >
      {(errors) => (
        <>
          <Card title="Fiyat" note={isImage ? IMAGE_PRICE_NOTE : TOKEN_PRICE_NOTE}>
            <PriceFields
              errors={errors}
              current={model.current_price}
              kind={isImage ? "image" : "text"}
            />
          </Card>
          <Card
            title="Başlangıç"
            note="Başlamış bir fiyat silinemez. Yanlış yazarsan yeni bir fiyat eklersin."
          >
            <StartFields error={errors.valid_from} />
          </Card>
        </>
      )}
    </ModelForm>
  );
}

function StartFields({ error }: { error?: string }) {
  const [isLater, setIsLater] = useState(false);
  const choice = (value: string, text: string, checked: boolean) => (
    <label className="flex items-center gap-2">
      <input
        type="radio"
        name="start"
        value={value}
        checked={checked}
        onChange={() => setIsLater(value === "later")}
        className="size-4 accent-primary"
      />
      {text}
    </label>
  );
  return (
    <fieldset className="flex flex-col items-start gap-3">
      <legend className="sr-only">Fiyat ne zaman başlasın?</legend>
      {choice("now", "Hemen (bir dakika sonra)", !isLater)}
      {choice("later", "İleri bir tarihte", isLater)}
      {isLater && (
        <TextField
          name="valid_from"
          label="Tarih ve saat"
          hint="Türkiye saatiyle."
          type="datetime-local"
          // Sınır olmazsa tarayıcı yıla altı hane yazdırır ve klavyeyle saate geçilmez.
          max="9999-12-31T23:59"
          error={error}
        />
      )}
    </fieldset>
  );
}
