"use client";
// Metin modelinin fiyat alanları. Altındaki özet, yazılanın nasıl kaydedileceğini gösterir.
import { useRef, useState } from "react";

import type { PriceAmounts } from "@codit/api-client";

import { FIELD_TEXT } from "@/lib/field-text";
import { type PriceErrors, readTokenPrice } from "@/lib/price-form";
import { priceText, usdInput, usdText } from "@/lib/price-text";

import { FieldGrid } from "./model-form";
import { TextField } from "./text-field";

// current: alanlara baştan yazılacak fiyat.
type Props = { errors: PriceErrors; current?: PriceAmounts };

export function PriceFields({ errors, current }: Props) {
  const fieldsRef = useRef<HTMLFieldSetElement>(null);
  const [price, setPrice] = useState(current);

  const written = (amount?: number | null) => (amount == null ? "" : usdInput(amount));

  function summarize() {
    const form = new FormData();
    for (const input of fieldsRef.current!.querySelectorAll("input")) {
      form.set(input.name, input.value);
    }
    setPrice(readTokenPrice(form).price);
  }

  return (
    <fieldset ref={fieldsRef} onChange={summarize} className="flex flex-col gap-4">
      {/* Görünen başlığı kart yazar, bu yalnızca ekran okuyucu için. */}
      <legend className="sr-only">Fiyat (1 milyon token için dolar)</legend>
      <FieldGrid>
        <TextField
          name="input_per_mtok"
          defaultValue={written(current?.input_per_mtok)}
          {...FIELD_TEXT.input_per_mtok}
          inputMode="decimal"
          error={errors.input_per_mtok}
        />
        <TextField
          name="output_per_mtok"
          defaultValue={written(current?.output_per_mtok)}
          {...FIELD_TEXT.output_per_mtok}
          inputMode="decimal"
          error={errors.output_per_mtok}
        />
        <TextField
          name="cache_read_per_mtok"
          defaultValue={written(current?.cache_read_per_mtok)}
          {...FIELD_TEXT.cache_read_per_mtok}
          inputMode="decimal"
          error={errors.cache_read_per_mtok}
        />
        <TextField
          name="cache_write_per_mtok"
          defaultValue={written(current?.cache_write_per_mtok)}
          {...FIELD_TEXT.cache_write_per_mtok}
          inputMode="decimal"
          error={errors.cache_write_per_mtok}
        />
      </FieldGrid>
      <p role="status" className="text-sm text-muted-foreground">
        {price ? summaryText(price) : "Okuma ve yazma ücretini yazınca özeti burada görünür."}
      </p>
    </fieldset>
  );
}

function summaryText(price: PriceAmounts) {
  const cache = (amount: number | null) => (amount === null ? "yok" : usdText(amount));
  const { cache_read_per_mtok: read, cache_write_per_mtok: write } = FIELD_TEXT;
  return `${priceText(price)}. ${read.label}: ${cache(price.cache_read_per_mtok)}. ${write.label}: ${cache(price.cache_write_per_mtok)}.`;
}
