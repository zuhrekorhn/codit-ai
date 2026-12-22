"use client";
// Kataloğa yeni model ekleme formu. Metin modeli ya da LiteLLM'den geçen OpenAI görsel modeli ekler.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FIELD_TEXT, IMAGE_FIELD_HINT, IMAGE_PRICE_NOTE, TOKEN_PRICE_NOTE } from "@/lib/field-text";
import {
  IMAGE_PROVIDERS,
  type NewModel,
  type NewModelKind,
  PROVIDERS,
  readNewModel,
} from "@/lib/model-form";
import { KIND_TEXT, PROVIDER_TEXT } from "@/lib/model-text";
import { addModel } from "@/lib/save-model";

import { Card } from "./card";
import { CapabilityFields, EffortField, FieldGrid, ModelForm, TokenFields } from "./model-form";
import { PriceFields } from "./price-fields";
import { SelectField, TextField } from "./text-field";

const KIND_HINT: Record<NewModelKind, string> = {
  text: "Sohbette cevap yazan model.",
  image:
    "Sohbette görsel çizen OpenAI modeli. Ekledikten sonra modelin sayfasında boyut tablosunu doldur, tablo dolmadan model açılmaz.",
};

export function AddModel() {
  const router = useRouter();
  const [kind, setKind] = useState<NewModelKind>("text");
  const isImage = kind === "image";

  async function save(model: NewModel) {
    const added = await addModel(model);
    if (!("id" in added)) return added;
    router.push(`/modeller/${added.id}`);
    router.refresh();
    return null;
  }

  return (
    <ModelForm
      read={readNewModel}
      save={save}
      submit={{ text: "Ekle", busy: "Ekleniyor…" }}
      cancelHref="/modeller"
    >
      {(errors) => (
        <>
          <Card title="Kimlik">
            <KindField kind={kind} onChange={setKind} />
            <FieldGrid>
              <TextField
                name="display_name"
                {...FIELD_TEXT.display_name}
                maxLength={100}
                error={errors.display_name}
              />
              <TextField name="code" {...FIELD_TEXT.code} maxLength={64} error={errors.code} />
              {/* Tür değişince seçim de baştan başlar, metinde seçilen sağlayıcı görselde olmayabilir. */}
              <SelectField
                key={kind}
                name="provider"
                {...FIELD_TEXT.provider}
                defaultValue={isImage ? IMAGE_PROVIDERS[0] : ""}
                error={errors.provider}
              >
                {!isImage && <option value="">Seç</option>}
                {(isImage ? IMAGE_PROVIDERS : PROVIDERS).map((provider) => (
                  <option key={provider} value={provider}>
                    {PROVIDER_TEXT[provider]}
                  </option>
                ))}
              </SelectField>
              <TextField
                name="gateway_model_name"
                {...FIELD_TEXT.gateway_model_name}
                {...(isImage && { hint: IMAGE_FIELD_HINT.gateway_model_name })}
                error={errors.gateway_model_name}
              />
            </FieldGrid>
          </Card>
          {!isImage && (
            <Card title="Sınırlar ve yetenekler">
              <TokenFields errors={errors} />
              {/* Deneme kayıtlı model ister, burada denenemez. Test durumundaki modeli kimse kullanamaz. */}
              <EffortField
                note={
                  'Her model her seçeneği desteklemez. Ekledikten sonra, modeli açmadan önce "Dene" ile kontrol et.'
                }
                errors={errors}
              />
              <CapabilityFields error={errors.capabilities} />
            </Card>
          )}
          <Card title="Fiyat" note={isImage ? IMAGE_PRICE_NOTE : TOKEN_PRICE_NOTE}>
            <PriceFields errors={errors} kind={kind} />
          </Card>
        </>
      )}
    </ModelForm>
  );
}

type KindProps = { kind: NewModelKind; onChange: (kind: NewModelKind) => void };

function KindField({ kind, onChange }: KindProps) {
  return (
    <fieldset className="flex flex-col gap-2 text-sm" aria-describedby="kind-aciklama">
      <legend className="mb-2 font-medium">Tür</legend>
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        {(["text", "image"] as const).map((value) => (
          <label key={value} className="flex items-center gap-2">
            <input
              type="radio"
              name="kind"
              value={value}
              checked={kind === value}
              onChange={() => onChange(value)}
              className="size-4 accent-primary"
            />
            {KIND_TEXT[value]}
          </label>
        ))}
      </div>
      <p id="kind-aciklama" className="text-muted-foreground">
        {KIND_HINT[kind]}
      </p>
    </fieldset>
  );
}
