"use client";
// Modelin bilgilerini düzenleme formu.
import { useRouter } from "next/navigation";

import type { AdminModel } from "@codit/api-client";

import { FIELD_TEXT } from "@/lib/field-text";
import { isKnownCapability, type ModelChanges, readForm } from "@/lib/model-form";
import { saveModel } from "@/lib/save-model";

import { Card } from "./card";
import { CapabilityFields, FieldGrid, ModelForm, TokenFields } from "./model-form";
import { TextField } from "./text-field";

export function EditModel({ model }: { model: AdminModel }) {
  const router = useRouter();
  const modelPage = `/modeller/${model.id}`;
  const unknown = model.capabilities.filter((name) => !isKnownCapability(name));

  async function save(changes: ModelChanges) {
    if (Object.keys(changes).length > 0) {
      const failed = await saveModel(model.id, changes);
      if (failed) return failed;
    }
    router.push(modelPage);
    router.refresh();
    return null;
  }

  return (
    <ModelForm
      read={(form) => readForm(form, model)}
      save={save}
      submit={{ text: "Kaydet", busy: "Kaydediliyor…" }}
      cancelHref={modelPage}
    >
      {(errors) => (
        <>
          <Card title="Kimlik" note={lockedText(model)}>
            <FieldGrid>
              <TextField
                name="display_name"
                {...FIELD_TEXT.display_name}
                defaultValue={model.display_name}
                maxLength={100}
                error={errors.display_name}
              />
              {model.status === "test" && (
                <TextField
                  name="gateway_model_name"
                  {...FIELD_TEXT.gateway_model_name}
                  defaultValue={model.gateway_model_name}
                  error={errors.gateway_model_name}
                />
              )}
            </FieldGrid>
          </Card>
          <Card title={model.kind === "text" ? "Sınırlar ve yetenekler" : "Yetenekler"}>
            {model.kind === "text" && <TokenFields model={model} errors={errors} />}
            <CapabilityFields selected={model.capabilities}>
              {unknown.length > 0 && (
                <p className="w-full text-muted-foreground">
                  Aynı kalacak diğer yetenekler: {unknown.join(", ")}
                </p>
              )}
            </CapabilityFields>
          </Card>
        </>
      )}
    </ModelForm>
  );
}

function lockedText(model: AdminModel) {
  const always = "Sistemdeki sabit adı, sağlayıcı, geçit ve tür hiç değişmez.";
  if (model.status === "test") return always;
  return `${always} ${FIELD_TEXT.gateway_model_name.label} artık değişmez, çünkü model test durumunda değil.`;
}
