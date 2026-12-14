"use client";
// Kataloğa yeni model ekleme formu. Şimdilik yalnızca metin modeli ekler.
import { useRouter } from "next/navigation";

import { type NewModel, PROVIDERS, readNewModel } from "@/lib/model-form";
import { PROVIDER_TEXT } from "@/lib/model-text";
import { addModel } from "@/lib/save-model";

import { Card } from "./card";
import { CapabilityFields, FieldGrid, ModelForm, TokenFields } from "./model-form";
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
                label="Görünen ad"
                maxLength={100}
                error={errors.display_name}
              />
              <TextField
                name="code"
                label="Kod"
                hint="Modelin sabit adı, sonradan değişmez. Örneğin claude-sonnet."
                maxLength={64}
                error={errors.code}
              />
              <SelectField name="provider" label="Sağlayıcı" error={errors.provider}>
                <option value="">Seç</option>
                {PROVIDERS.map((provider) => (
                  <option key={provider} value={provider}>
                    {PROVIDER_TEXT[provider]}
                  </option>
                ))}
              </SelectField>
              <TextField
                name="gateway_model_name"
                label="Geçit adı"
                hint="LiteLLM ayarındaki ad. Model açıldıktan sonra değişmez."
                error={errors.gateway_model_name}
              />
            </FieldGrid>
          </Card>
          <Card title="Sınırlar ve yetenekler">
            <TokenFields errors={errors} />
            <CapabilityFields />
          </Card>
          <Card title="Fiyat" note="1 milyon token için dolar">
            <PriceFields errors={errors} />
          </Card>
        </>
      )}
    </ModelForm>
  );
}
