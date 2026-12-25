"use client";
// Görsel modelinin boyut tablosunu düzenleme formu. Tablo her kayıtta baştan yazılır.
import { useRouter } from "next/navigation";

import type { AdminModel } from "@codit/api-client";

import {
  type Aspect,
  ASPECT_TEXT,
  ASPECTS,
  type Draft,
  fieldName,
  type ImageOption,
  isOptional,
  type OptionErrors,
  QUALITY_TEXT,
  readImageOptions,
  startingRows,
} from "@/lib/image-options";
import { saveImageOptions } from "@/lib/save-model";
import { tokenCountText } from "@/lib/token-count";

import { Card } from "./card";
import { ModelForm } from "./model-form";
import { TextField } from "./text-field";

export function EditImageOptions({ model }: { model: AdminModel }) {
  const router = useRouter();
  const modelPage = `/modeller/${model.id}`;
  const rows = startingRows(model);
  const isSuggested = model.image_options.length === 0 && rows.some((row) => row.width);

  async function save(options: ImageOption[]) {
    const failed = await saveImageOptions(model.id, options);
    if (failed) return failed;
    router.push(modelPage);
    router.refresh();
    return null;
  }

  return (
    <ModelForm<ImageOption[], OptionErrors>
      read={(form) => readImageOptions(form, model)}
      save={save}
      submit={{ text: "Tabloyu kaydet", busy: "Kaydediliyor…" }}
      cancelHref={modelPage}
    >
      {(errors) => (
        <>
          {isSuggested && (
            <p className="rounded-xl border bg-card px-5 py-4 text-sm">
              Değerler gerçek modelle yaptığım ölçümlerden geldi (19 Aralık, #350 ve 21 Aralık, #640
              ve 25 Aralık, #902). Satırların hepsi ölçüldü.
            </p>
          )}
          {ASPECTS.map((aspect) => (
            <Card key={aspect} title={ASPECT_TEXT[aspect]} note={noteOf(aspect)}>
              {rows
                .filter((row) => row.aspect === aspect)
                .map((row) => (
                  <OptionRow key={row.quality} row={row} errors={errors} />
                ))}
            </Card>
          ))}
        </>
      )}
    </ModelForm>
  );
}

function noteOf(aspect: Aspect) {
  if (aspect === "square") {
    return "Ölçmediğin satıra tahmin yaz ve ölçüldü işaretini boş bırak. Tahmin, o kalitenin en büyük ölçümünden küçük olmasın.";
  }
  if (isOptional(aspect)) return "İsteğe bağlı. Model bu oranı üretemiyorsa satırları boş bırak.";
  return undefined;
}

function OptionRow({ row, errors }: { row: Draft; errors: OptionErrors }) {
  const name = (part: Parameters<typeof fieldName>[2]) => fieldName(row.aspect, row.quality, part);
  const written = (value?: number) => (value === undefined ? "" : String(value));
  const measuredError = errors[name("measured")];
  return (
    <fieldset className="flex flex-col gap-3 border-t pt-4 first-of-type:border-t-0 first-of-type:pt-0">
      <legend className="mb-3 font-medium">
        {ASPECT_TEXT[row.aspect]}, {QUALITY_TEXT[row.quality].toLowerCase()} kalite
      </legend>
      <div className="grid items-start gap-4 sm:grid-cols-3">
        <TextField
          name={name("width")}
          label="Genişlik (piksel)"
          inputMode="numeric"
          defaultValue={written(row.width)}
          error={errors[name("width")]}
        />
        <TextField
          name={name("height")}
          label="Yükseklik (piksel)"
          inputMode="numeric"
          defaultValue={written(row.height)}
          error={errors[name("height")]}
        />
        <TextField
          name={name("expected_output_tokens")}
          label="Görsel token'ı"
          inputMode="numeric"
          defaultValue={
            row.expected_output_tokens === undefined
              ? ""
              : tokenCountText(row.expected_output_tokens)
          }
          error={errors[name("expected_output_tokens")]}
        />
      </div>
      <div className="flex flex-col gap-1.5 text-sm">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            name={name("measured")}
            defaultChecked={row.measured}
            aria-invalid={measuredError ? true : undefined}
            aria-describedby={measuredError ? `${name("measured")}-hata` : undefined}
            className="size-4 accent-primary"
          />
          Gerçek modelle ölçüldü
        </label>
        {measuredError && (
          <p id={`${name("measured")}-hata`} data-error className="text-destructive">
            {measuredError}
          </p>
        )}
      </div>
    </fieldset>
  );
}
