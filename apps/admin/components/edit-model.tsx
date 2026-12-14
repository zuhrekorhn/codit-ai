"use client";
// Modelin bilgilerini düzenleme formu.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type SubmitEvent, useEffect, useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { CAPABILITIES, isKnownCapability, readForm } from "@/lib/model-form";
import { type NotSaved, saveModel } from "@/lib/save-model";

import { FailureText } from "./failure";
import { TextField } from "./text-field";

const NUMBER = new Intl.NumberFormat("tr");
const number = (value: number | null) => (value === null ? "" : NUMBER.format(value));

export function EditModel({ model }: { model: AdminModel }) {
  const router = useRouter();
  const formRef = useRef<HTMLFormElement>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [notSaved, setNotSaved] = useState<NotSaved | null>(null);

  const errors = notSaved && "fields" in notSaved ? notSaved.fields : {};
  const modelPage = `/modeller/${model.id}`;
  const unknown = model.capabilities.filter((name) => !isKnownCapability(name));

  // Hatalar ekrana yazıldıktan sonra klavye ilk hatalı alana gider.
  useEffect(() => {
    formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [notSaved]);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    const { changes, errors } = readForm(new FormData(event.currentTarget), model);
    if (Object.keys(errors).length > 0) return setNotSaved({ fields: errors });

    if (Object.keys(changes).length > 0) {
      setIsSaving(true);
      setNotSaved(null);
      const failed = await saveModel(model.id, changes);
      setIsSaving(false);
      if (failed) return setNotSaved(failed);
    }
    router.push(modelPage);
    router.refresh();
  }

  return (
    <form
      ref={formRef}
      noValidate
      onSubmit={(event) => void submit(event)}
      className="flex max-w-xl flex-col gap-5"
    >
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
      {model.kind === "text" && (
        <>
          <TextField
            name="context_window"
            label="Bağlam penceresi (token)"
            inputMode="numeric"
            defaultValue={number(model.context_window)}
            error={errors.context_window}
          />
          <TextField
            name="max_output_tokens"
            label="En uzun cevap (token)"
            inputMode="numeric"
            defaultValue={number(model.max_output_tokens)}
            error={errors.max_output_tokens}
          />
        </>
      )}
      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="mb-2 font-medium">Yetenekler</legend>
        {Object.entries(CAPABILITIES).map(([name, label]) => (
          <label key={name} className="flex items-center gap-2">
            <input
              type="checkbox"
              name="capabilities"
              value={name}
              defaultChecked={model.capabilities.includes(name)}
              className="size-4 accent-primary"
            />
            {label}
          </label>
        ))}
        {unknown.length > 0 && (
          <p className="text-muted-foreground">
            Aynı kalacak diğer yetenekler: {unknown.join(", ")}
          </p>
        )}
      </fieldset>
      <p className="text-sm text-muted-foreground">
        Kod, sağlayıcı, geçit ve tür hiç değişmez.
        {model.status !== "test" && " Geçit adı artık değişmez, çünkü model test durumunda değil."}
      </p>
      {notSaved && "failure" in notSaved && (
        <div role="alert" className="text-sm">
          <FailureText failure={notSaved.failure} inNewTab />
        </div>
      )}
      <div className="flex gap-2">
        <Button type="submit" aria-disabled={isSaving} className="aria-disabled:opacity-50">
          {isSaving ? "Kaydediliyor…" : "Kaydet"}
        </Button>
        <Button asChild variant="outline">
          <Link href={modelPage}>Vazgeç</Link>
        </Button>
      </div>
    </form>
  );
}
