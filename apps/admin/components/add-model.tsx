"use client";
// Kataloğa yeni model ekleme formu. Şimdilik yalnızca metin modeli ekler.
import { useRouter } from "next/navigation";

import { FIELD_TEXT, TOKEN_PRICE_NOTE } from "@/lib/field-text";
import { type NewModel, PROVIDERS, readNewModel } from "@/lib/model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";
import { addModel } from "@/lib/save-model";

import { Card } from "./card";
import { CapabilityFields, EffortField, FieldGrid, ModelForm, TokenFields } from "./model-form";
import { PriceFields } from "./price-fields";
import { SelectField, TextField } from "./text-field";

export function AddModel() {
  const router = useRouter();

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
            <FieldGrid>
              <TextField
                name="display_name"
                {...FIELD_TEXT.display_name}
                maxLength={100}
                error={errors.display_name}
              />
              <TextField name="code" {...FIELD_TEXT.code} maxLength={64} error={errors.code} />
              <SelectField name="provider" {...FIELD_TEXT.provider} error={errors.provider}>
                <option value="">Seç</option>
                {PROVIDERS.map((provider) => (
                  <option key={provider} value={provider}>
                    {PROVIDER_TEXT[provider]}
                  </option>
                ))}
              </SelectField>
              <TextField
                name="gateway_model_name"
                {...FIELD_TEXT.gateway_model_name}
                error={errors.gateway_model_name}
              />
            </FieldGrid>
          </Card>
          <Card title="Sınırlar ve yetenekler">
            <TokenFields errors={errors} />
            {/* Deneme kayıtlı model ister, burada denenemez. Test durumundaki modeli kimse kullanamaz. */}
            <EffortField
              note={
                'Her model her seçeneği desteklemez. Ekledikten sonra, modeli açmadan önce "Dene" ile kontrol et.'
              }
              errors={errors}
            />
            <CapabilityFields />
          </Card>
          <Card title="Fiyat" note={TOKEN_PRICE_NOTE}>
            <PriceFields errors={errors} />
          </Card>
        </>
      )}
    </ModelForm>
  );
}
