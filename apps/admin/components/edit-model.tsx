"use client";
// Modelin bilgilerini düzenleme formu.
import { useRouter } from "next/navigation";

import type { AdminModel } from "@codit/api-client";

import { isKnownCapability, type ModelChanges, readForm } from "@/lib/model-form";
import { saveModel } from "@/lib/save-model";

import { CapabilityFields, ModelForm, TokenFields } from "./model-form";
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
          <TextField
            name="display_name"
            label="Görünen ad"
            defaultValue={model.display_name}
            maxLength={100}
            error={errors.display_name}
          />
          {model.status === "test" && (
            <TextField
              name="gateway_model_name"
              label="Geçit adı"
              hint="LiteLLM ayarındaki ad. Model açıldıktan sonra değişmez."
              defaultValue={model.gateway_model_name}
              error={errors.gateway_model_name}
            />
          )}
          {model.kind === "text" && <TokenFields model={model} errors={errors} />}
          <CapabilityFields selected={model.capabilities}>
            {unknown.length > 0 && (
              <p className="text-muted-foreground">
                Aynı kalacak diğer yetenekler: {unknown.join(", ")}
              </p>
            )}
          </CapabilityFields>
          <p className="text-sm text-muted-foreground">
            Kod, sağlayıcı, geçit ve tür hiç değişmez.
            {model.status !== "test" &&
              " Geçit adı artık değişmez, çünkü model test durumunda değil."}
          </p>
        </>
      )}
    </ModelForm>
  );
}
