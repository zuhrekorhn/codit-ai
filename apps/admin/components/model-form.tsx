// Ekleme ve düzenleme formlarının ortak parçaları.
import Link from "next/link";
import { type ReactNode, type SubmitEvent, useEffect, useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { CAPABILITIES, type FieldErrors } from "@/lib/model-form";
import type { NotSaved } from "@/lib/save-model";

import { FailureText } from "./failure";
import { TextField } from "./text-field";

type Props<T> = {
  // Yazılanları denetler. Hata varsa istek gitmez.
  read: (form: FormData) => { value: T; errors: FieldErrors };
  // Kaydeder ve başka sayfaya geçer. Kaydedemezse nedenini döner.
  save: (value: T) => Promise<NotSaved | null>;
  submit: { text: string; busy: string };
  cancelHref: string;
  children: (errors: FieldErrors) => ReactNode;
};

export function ModelForm<T>({ read, save, submit, cancelHref, children }: Props<T>) {
  const formRef = useRef<HTMLFormElement>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [notSaved, setNotSaved] = useState<NotSaved | null>(null);

  // Hatalar ekrana yazıldıktan sonra klavye ilk hatalı alana gider.
  useEffect(() => {
    formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [notSaved]);

  async function send(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving) return;
    const { value, errors } = read(new FormData(event.currentTarget));
    if (Object.keys(errors).length > 0) return setNotSaved({ fields: errors });

    setIsSaving(true);
    setNotSaved(null);
    const failed = await save(value);
    // Başarılıysa düğme kapalı kalır, yeni sayfa açılana kadar ikinci istek gitmez.
    if (!failed) return;
    setIsSaving(false);
    setNotSaved(failed);
  }

  return (
    <form
      ref={formRef}
      noValidate
      onSubmit={(event) => void send(event)}
      className="flex max-w-xl flex-col gap-5"
    >
      {children(notSaved && "fields" in notSaved ? notSaved.fields : {})}
      {notSaved && "failure" in notSaved && (
        <div role="alert" className="text-sm">
          <FailureText failure={notSaved.failure} inNewTab />
        </div>
      )}
      <div className="flex gap-2">
        <Button type="submit" aria-disabled={isSaving} className="aria-disabled:opacity-50">
          {isSaving ? submit.busy : submit.text}
        </Button>
        <Button asChild variant="outline">
          <Link href={cancelHref}>Vazgeç</Link>
        </Button>
      </div>
    </form>
  );
}

const NUMBER = new Intl.NumberFormat("tr");
const number = (value?: number | null) => (value ? NUMBER.format(value) : "");

export function TokenFields({ model, errors }: { model?: AdminModel; errors: FieldErrors }) {
  return (
    <>
      <TextField
        name="context_window"
        label="Bağlam penceresi (token)"
        inputMode="numeric"
        defaultValue={number(model?.context_window)}
        error={errors.context_window}
      />
      <TextField
        name="max_output_tokens"
        label="En uzun cevap (token)"
        inputMode="numeric"
        defaultValue={number(model?.max_output_tokens)}
        error={errors.max_output_tokens}
      />
    </>
  );
}

type CapabilityProps = { selected?: string[]; children?: ReactNode };

export function CapabilityFields({ selected = [], children }: CapabilityProps) {
  return (
    <fieldset className="flex flex-col gap-2 text-sm">
      <legend className="mb-2 font-medium">Yetenekler</legend>
      {Object.entries(CAPABILITIES).map(([name, label]) => (
        <label key={name} className="flex items-center gap-2">
          <input
            type="checkbox"
            name="capabilities"
            value={name}
            defaultChecked={selected.includes(name)}
            className="size-4 accent-primary"
          />
          {label}
        </label>
      ))}
      {children}
    </fieldset>
  );
}
