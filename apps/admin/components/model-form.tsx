// Ekleme ve düzenleme formlarının ortak parçaları.
import Link from "next/link";
import { type ReactNode, type SubmitEvent, useEffect, useRef, useState } from "react";

import type { AdminModel, KnownModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { FIELD_TEXT } from "@/lib/field-text";
import { CAPABILITIES, type FieldErrors } from "@/lib/model-form";
import { effortChoices, NO_EFFORT, UNSET_EFFORT } from "@/lib/model-text";
import type { NotSaved } from "@/lib/save-model";

import { FailureText } from "./failure";
import { SelectField, TextField } from "./text-field";

// E: alanların hataları. Boyut tablosu gibi formların alanları modelinkilerden farklı.
type Props<T, E extends object> = {
  // Yazılanları denetler. Hata varsa istek gitmez.
  read: (form: FormData) => { value: T; errors: E };
  // Kaydeder ve başka sayfaya geçer. Kaydedemezse nedenini döner.
  save: (value: T) => Promise<NotSaved<E> | null>;
  submit: { text: string; busy: string };
  cancelHref: string;
  children: (errors: Partial<E>) => ReactNode;
};

export function ModelForm<T, E extends object = FieldErrors>({
  read,
  save,
  submit,
  cancelHref,
  children,
}: Props<T, E>) {
  const formRef = useRef<HTMLFormElement>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [notSaved, setNotSaved] = useState<NotSaved<E> | null>(null);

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
      // Klavyeyle gelinen alan alttaki çubuğun arkasında kalmasın diye scroll-mb var.
      className="flex max-w-3xl flex-col gap-4 [&_input]:scroll-mb-28 [&_select]:scroll-mb-28"
    >
      {children(notSaved && "fields" in notSaved ? notSaved.fields : {})}
      {/* Uzun formda da düğmeler ve kaydedememenin nedeni hep görünür. */}
      <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-x-4 gap-y-2 border-t bg-background py-3">
        {notSaved && "failure" in notSaved && (
          <div role="alert" className="min-w-0 flex-1 basis-64 text-sm">
            <FailureText failure={notSaved.failure} inNewTab />
          </div>
        )}
        <div className="flex gap-2">
          <Button asChild variant="outline">
            <Link href={cancelHref}>Vazgeç</Link>
          </Button>
          <Button type="submit" aria-disabled={isSaving} className="aria-disabled:opacity-50">
            {isSaving ? submit.busy : submit.text}
          </Button>
        </div>
      </div>
    </form>
  );
}

// Alanlar geniş ekranda iki sütun, telefonda alt alta durur.
export function FieldGrid({ children }: { children: ReactNode }) {
  return <div className="grid items-start gap-4 sm:grid-cols-2">{children}</div>;
}

const NUMBER = new Intl.NumberFormat("tr");
const number = (value?: number | null) => (value ? NUMBER.format(value) : "");

const inTokens = ({ label, hint }: { label: string; hint: string }, upper?: number | null) => ({
  label: `${label} (token)`,
  hint: upper ? `${hint} Sağlayıcının üst sınırı ${number(upper)}.` : hint,
});

type TokenProps = {
  model?: Pick<AdminModel, "context_window" | "max_output_tokens">;
  // Sağlayıcının izin verdiği en büyük değerler, biliniyorsa.
  upper?: Pick<KnownModel, "max_input_tokens" | "max_output_tokens"> | null;
  errors: FieldErrors;
};

export function TokenFields({ model, upper, errors }: TokenProps) {
  return (
    <FieldGrid>
      <TextField
        name="context_window"
        {...inTokens(FIELD_TEXT.context_window, upper?.max_input_tokens)}
        inputMode="numeric"
        defaultValue={number(model?.context_window)}
        error={errors.context_window}
      />
      <TextField
        name="max_output_tokens"
        {...inTokens(FIELD_TEXT.max_output_tokens, upper?.max_output_tokens)}
        inputMode="numeric"
        defaultValue={number(model?.max_output_tokens)}
        error={errors.max_output_tokens}
      />
    </FieldGrid>
  );
}

const NO_CHOICES = "Bu model buradaki düşünme ayarlarını kabul etmiyor.";

// note: ayarın o formda ne zaman ve nasıl denendiği.
// accepted: modelin kabul ettiği ayarlar, bilinmiyorsa undefined.
type EffortProps = {
  model?: AdminModel;
  accepted: string[] | undefined;
  note: string;
  errors: FieldErrors;
};

export function EffortField({ model, accepted, note, errors }: EffortProps) {
  const { label, hint } = FIELD_TEXT.reasoning_effort;
  // Düzenlemede ayar boşaltılırken de ücretli deneme yapılır, o not hep yazar.
  const isNoted = model || accepted?.length !== 0;
  const helpText = [accepted?.length === 0 && NO_CHOICES, isNoted && note]
    .filter(Boolean)
    .join(" ");
  const choices = effortChoices(accepted, model?.reasoning_effort ?? null);
  return (
    <SelectField
      name="reasoning_effort"
      label={label}
      hint={`${hint} ${helpText}`}
      defaultValue={model?.reasoning_effort ?? ""}
      error={errors.reasoning_effort}
    >
      {/* Yeni modelde ayar bilerek seçilir. Kendiliğinden Belirtilmedi gelseydi gözden kaçardı. */}
      {!model && choices.length > 0 && <option value="">Seç</option>}
      <option value={model ? "" : UNSET_EFFORT}>{NO_EFFORT}</option>
      {choices.map(({ effort, text }) => (
        <option key={effort} value={effort}>
          {text}
        </option>
      ))}
    </SelectField>
  );
}

type CapabilityProps = { selected?: string[]; error?: string; children?: ReactNode };

export function CapabilityFields({ selected = [], error, children }: CapabilityProps) {
  return (
    <fieldset className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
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
      {error && (
        <p data-error className="w-full text-destructive">
          {error}
        </p>
      )}
    </fieldset>
  );
}
