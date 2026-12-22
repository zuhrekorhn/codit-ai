"use client";
// Token fiyatının alanları. Altındaki özet, yazılanın nasıl kaydedileceğini gösterir.
// Görsel modelinde yalnızca okuma ve yazma ücreti vardır, servis ötekileri reddeder.
import { useRef, useState } from "react";

import type { PriceAmounts } from "@codit/api-client";

import { FIELD_TEXT, IMAGE_FIELD_HINT, LONG_INPUT_TEXT } from "@/lib/field-text";
import type { NewModelKind } from "@/lib/model-form";
import { LONG_INPUT, type PriceErrors, readTokenPrice } from "@/lib/price-form";
import { longPriceText, priceText, searchPriceText, usdInput, usdText } from "@/lib/price-text";
import { tokenCountText } from "@/lib/token-count";

import { FieldGrid } from "./model-form";
import { TextField } from "./text-field";

const written = (amount?: number | null) => (amount == null ? "" : usdInput(amount));

// current: alanlara baştan yazılacak fiyat. onRead: alanlar değişince okunan fiyat.
type Props = {
  errors: PriceErrors;
  current?: PriceAmounts;
  kind?: NewModelKind;
  onRead?: (price: PriceAmounts | undefined) => void;
};

export function PriceFields({ errors, current, kind = "text", onRead }: Props) {
  const isImage = kind === "image";
  const fieldsRef = useRef<HTMLFieldSetElement>(null);
  const [price, setPrice] = useState(current);

  function summarize() {
    const form = new FormData();
    for (const input of fieldsRef.current!.querySelectorAll("input")) {
      if (input.type !== "checkbox" || input.checked) form.set(input.name, input.value);
    }
    const read = readTokenPrice(form).price;
    setPrice(read);
    onRead?.(read);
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
          {...(isImage && { hint: IMAGE_FIELD_HINT.input_per_mtok })}
          inputMode="decimal"
          error={errors.input_per_mtok}
        />
        <TextField
          name="output_per_mtok"
          defaultValue={written(current?.output_per_mtok)}
          {...FIELD_TEXT.output_per_mtok}
          {...(isImage && { hint: IMAGE_FIELD_HINT.output_per_mtok })}
          inputMode="decimal"
          error={errors.output_per_mtok}
        />
      </FieldGrid>
      {!isImage && <ExtraFields errors={errors} current={current} />}
      <p role="status" className="text-sm text-muted-foreground">
        {price
          ? summaryText(price, isImage)
          : "Okuma ve yazma ücretini yazınca özeti burada görünür."}
      </p>
    </fieldset>
  );
}

// Önbellek ve arama fiyatları, uzun girişteki zam. Yalnızca metin modelinde var.
function ExtraFields({ errors, current }: Omit<Props, "kind" | "onRead">) {
  const [hasLongInput, setHasLongInput] = useState(current?.long_above_tokens != null);

  return (
    <>
      <FieldGrid>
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
        <TextField
          name="web_search_per_call"
          defaultValue={written(current?.web_search_per_call)}
          {...FIELD_TEXT.web_search_per_call}
          inputMode="decimal"
          error={errors.web_search_per_call}
        />
      </FieldGrid>
      <div className="flex flex-col gap-1.5 border-t pt-4 text-sm">
        <label className="flex items-center gap-2 font-medium">
          <input
            type="checkbox"
            name={LONG_INPUT}
            checked={hasLongInput}
            onChange={(event) => setHasLongInput(event.currentTarget.checked)}
            aria-describedby={`${LONG_INPUT}-aciklama`}
            className="size-4 accent-primary"
          />
          {LONG_INPUT_TEXT.label}
        </label>
        <p id={`${LONG_INPUT}-aciklama`} className="text-muted-foreground">
          {LONG_INPUT_TEXT.hint}
        </p>
      </div>
      {hasLongInput && (
        <>
          <TextField
            name="long_above_tokens"
            defaultValue={
              current?.long_above_tokens == null ? "" : tokenCountText(current.long_above_tokens)
            }
            label={`${FIELD_TEXT.long_above_tokens.label} (token)`}
            hint={FIELD_TEXT.long_above_tokens.hint}
            inputMode="numeric"
            error={errors.long_above_tokens}
          />
          <FieldGrid>
            <TextField
              name="long_input_per_mtok"
              defaultValue={written(current?.long_input_per_mtok)}
              {...FIELD_TEXT.long_input_per_mtok}
              inputMode="decimal"
              error={errors.long_input_per_mtok}
            />
            <TextField
              name="long_output_per_mtok"
              defaultValue={written(current?.long_output_per_mtok)}
              {...FIELD_TEXT.long_output_per_mtok}
              inputMode="decimal"
              error={errors.long_output_per_mtok}
            />
            <TextField
              name="long_cache_read_per_mtok"
              defaultValue={written(current?.long_cache_read_per_mtok)}
              {...FIELD_TEXT.long_cache_read_per_mtok}
              inputMode="decimal"
              error={errors.long_cache_read_per_mtok}
            />
            <TextField
              name="long_cache_write_per_mtok"
              defaultValue={written(current?.long_cache_write_per_mtok)}
              {...FIELD_TEXT.long_cache_write_per_mtok}
              inputMode="decimal"
              error={errors.long_cache_write_per_mtok}
            />
          </FieldGrid>
        </>
      )}
    </>
  );
}

function summaryText(price: PriceAmounts, isImage: boolean) {
  // Görselde önbellek ve zam hiç yok, "önbellek: yok" yazmak eksik bırakılmış gibi okunurdu.
  if (isImage) return `${priceText(price)}.`;
  const cache = (amount: number | null) => (amount === null ? "yok" : usdText(amount));
  const { cache_read_per_mtok: read, cache_write_per_mtok: write } = FIELD_TEXT;
  const long = longPriceText(price);
  const perSearch = price.web_search_per_call;
  const search = perSearch == null ? "" : ` ${searchPriceText(perSearch)}.`;
  return `${priceText(price)}. ${read.label}: ${cache(price.cache_read_per_mtok)}. ${write.label}: ${cache(price.cache_write_per_mtok)}.${search}${long ? ` ${long}.` : ""}`;
}
