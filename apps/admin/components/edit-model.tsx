"use client";
// Modelin bilgilerini düzenleme formu.
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";

import { FIELD_TEXT } from "@/lib/field-text";
import { isKnownCapability, type ModelChanges, readForm } from "@/lib/model-form";
import { type NotSaved, saveModel } from "@/lib/save-model";
import { keepTry } from "@/lib/saved-try";
import { type Tried, tryModel } from "@/lib/try-model";

import { Card } from "./card";
import { CapabilityFields, EffortField, ModelForm, TokenFields } from "./model-form";
import { TextField } from "./text-field";

// efforts: modelin kabul ettiği düşünme ayarları, bilinmiyorsa undefined.
type Props = { model: AdminModel; efforts?: string[] };

export function EditModel({ model, efforts }: Props) {
  const router = useRouter();
  const modelPage = `/modeller/${model.id}`;
  const unknown = model.capabilities.filter((name) => !isKnownCapability(name));

  const [isTrying, setIsTrying] = useState(false);
  // Modelin cevap verdiği son ayar. Kaydetme başarısız olursa aynı ayar için yeniden ücret ödenmez.
  const worksWith = useRef<{ effort: ModelChanges["reasoning_effort"]; tried: Tried }>(null);

  // Modelin desteklemediği ayar kaydedilirse o modelden kimse cevap alamaz, önce denenir.
  async function tryEffort(effort: AdminModel["reasoning_effort"]) {
    setIsTrying(true);
    const tried = await tryModel(model.id, effort);
    setIsTrying(false);
    const problem = problemOf(tried);
    if (!problem) worksWith.current = { effort, tried };
    return problem;
  }

  async function save(changes: ModelChanges) {
    if (Object.keys(changes).length > 0) {
      const effort = changes.reasoning_effort;
      const isNew = effort !== undefined && effort !== worksWith.current?.effort;
      if (isNew) {
        const problem = await tryEffort(effort);
        if (problem) return problem;
      }
      const tried = effort === undefined ? null : worksWith.current?.tried;
      const failed = await saveModel(model.id, changes);
      if (failed) return isNew ? withSpending(failed, tried?.spending) : failed;
      if (tried) keepTry(model.id, tried);
    }
    router.push(modelPage);
    router.refresh();
    return null;
  }

  return (
    <ModelForm
      read={(form) => readForm(form, model)}
      save={save}
      submit={{ text: "Kaydet", busy: isTrying ? "Model deneniyor…" : "Kaydediliyor…" }}
      cancelHref={modelPage}
    >
      {(errors) => (
        <>
          {model.status === "test" && (
            <Card title="Sağlayıcı ve model">
              <TextField
                name="gateway_model_name"
                {...FIELD_TEXT.gateway_model_name}
                defaultValue={model.gateway_model_name}
                error={errors.gateway_model_name}
              />
            </Card>
          )}
          <Card title="Kullanıcı nasıl görecek" note={lockedText(model)}>
            <TextField
              name="display_name"
              {...FIELD_TEXT.display_name}
              defaultValue={model.display_name}
              maxLength={100}
              error={errors.display_name}
            />
          </Card>
          <Card title={model.kind === "text" ? "Sınırlar ve yetenekler" : "Yetenekler"}>
            {model.kind === "text" && (
              <>
                <TokenFields model={model} errors={errors} />
                <EffortField
                  model={model}
                  accepted={efforts}
                  note="Ayarı değiştirirsen kaydetmeden önce modele kısa bir mesaj gider. Gerçek modelde bu deneme ücretlidir."
                  errors={errors}
                />
              </>
            )}
            <CapabilityFields selected={model.capabilities} error={errors.capabilities}>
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

// Model ayarla cevap verdiyse null döner.
function problemOf(tried: Tried): NotSaved | null {
  if (tried.ok) {
    if (tried.answer.trim()) return null;
    return withSpending(notSaved("Model bu ayarla bağlandı ama metin yazmadı."), tried.spending);
  }
  if (tried.isRejected) {
    const text =
      "Model bu ayarla gelen isteği kabul etmedi, değişiklikler kaydedilmedi. Başka bir seçenek seç.";
    return { fields: { reasoning_effort: [text, tried.spending].filter(Boolean).join(" ") } };
  }
  return withSpending(notSaved(tried.text, tried.signedOut), tried.spending);
}

// Kaydedilemese de deneme yapıldı, tutarı hatanın yanında yazar.
function withSpending(problem: NotSaved, spending?: string | null): NotSaved {
  if (!spending || !("failure" in problem)) return problem;
  const { failure } = problem;
  return { failure: { ...failure, text: `${failure.text} ${spending}` } };
}

const notSaved = (reason: string, signedOut = false): NotSaved => ({
  failure: { text: `Değişiklikler kaydedilmedi. ${reason}`, signedOut },
});

function lockedText(model: AdminModel) {
  const always = "Sistemdeki sabit adı, sağlayıcı, geçit ve tür hiç değişmez.";
  if (model.status === "test") return always;
  return `${always} ${FIELD_TEXT.gateway_model_name.label} artık değişmez, çünkü model test durumunda değil.`;
}
