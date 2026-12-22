"use client";
// Kataloğa yeni model ekleme formu. Metin modeli ya da LiteLLM'den geçen OpenAI görsel modeli ekler.
import { useRouter } from "next/navigation";
import { Fragment, useState } from "react";

import type { KnownModel } from "@codit/api-client";

import {
  FIELD_TEXT,
  IMAGE_FIELD_HINT,
  IMAGE_PRICE_NOTE,
  KNOWN_NAME_HINT,
  PRICE_PAGES,
  TOKEN_PRICE_NOTE,
} from "@/lib/field-text";
import { findKnown, startingValues } from "@/lib/known-model-form";
import {
  IMAGE_PROVIDERS,
  type NewModel,
  type NewModelKind,
  PRICE_CHECKED,
  PRICE_FILLED,
  PROVIDERS,
  readNewModel,
} from "@/lib/model-form";
import { KIND_TEXT, PROVIDER_TEXT } from "@/lib/model-text";
import { shortPriceText } from "@/lib/price-text";
import type { Provider } from "@/lib/providers";
import { addModel } from "@/lib/save-model";

import { Card } from "./card";
import { KnownModelNote } from "./known-model-note";
import { CapabilityFields, EffortField, FieldGrid, ModelForm, TokenFields } from "./model-form";
import { PriceFields } from "./price-fields";
import { SelectField, TextField } from "./text-field";

const KIND_HINT: Record<NewModelKind, string> = {
  text: "Sohbette cevap yazan model.",
  image:
    "Sohbette görsel çizen OpenAI modeli. Ekledikten sonra modelin sayfasında boyut tablosunu doldur, tablo dolmadan model açılmaz.",
};

type Props = {
  // Bilinen modeller. Okunamadıysa null, form elle doldurulur.
  known: KnownModel[] | null;
  // Sağlayıcının sayfasından gelindiyse o seçili açılır.
  provider?: NewModel["provider"];
};

export function AddModel({ known, provider }: Props) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [chosenKind, setKind] = useState<NewModelKind>("text");
  const found = known && findKnown(name, known);
  // Çalıştırılamayan model forma yazılmaz.
  const filled = found?.is_supported ? found : null;
  const kind = filled?.kind ?? chosenKind;
  const isImage = kind === "image";
  const values = filled && startingValues(filled);
  const suggested = known?.filter(
    (model) =>
      model.is_supported &&
      !model.catalog_model_id &&
      (provider === undefined || model.provider === provider),
  );

  async function save(model: NewModel) {
    // Tanınan model kısa adıyla da yazılabilir, kataloğa tam adı gider.
    const full = filled?.gateway_model_name ?? model.gateway_model_name;
    const added = await addModel({ ...model, gateway_model_name: full });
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
      cancelHref={provider ? `/saglayicilar/${provider}` : "/modeller"}
    >
      {(errors) => (
        <>
          <Card title="Model">
            <TextField
              name="gateway_model_name"
              {...FIELD_TEXT.gateway_model_name}
              hint={known ? KNOWN_NAME_HINT : nameHint(isImage)}
              value={name}
              onChange={(event) => setName(event.currentTarget.value)}
              onBlur={() => filled && setName(filled.gateway_model_name)}
              list="bilinen-modeller"
              error={errors.gateway_model_name}
            />
            <datalist id="bilinen-modeller">
              {suggested?.map((model) => (
                <option key={model.gateway_model_name} value={model.gateway_model_name}>
                  {model.price ? shortPriceText(model.price) : "Fiyatı bilinmiyor"}
                </option>
              ))}
            </datalist>
            {known && (
              <div role="status" className="empty:hidden">
                {found && <KnownModelNote model={found} />}
              </div>
            )}
          </Card>
          {/* Başka bir model tanınınca öncekinin bilgileri kalmasın diye alanlar baştan kurulur. */}
          <Fragment key={filled?.gateway_model_name ?? ""}>
            <Card title="Kimlik">
              <KindField kind={kind} onChange={setKind} isLocked={filled !== null} />
              <FieldGrid>
                <TextField
                  name="display_name"
                  {...FIELD_TEXT.display_name}
                  defaultValue={values?.display_name}
                  maxLength={100}
                  error={errors.display_name}
                />
                <TextField
                  name="code"
                  {...FIELD_TEXT.code}
                  defaultValue={values?.code}
                  maxLength={64}
                  error={errors.code}
                />
                {/* Tür değişince seçim de baştan başlar, metinde seçilen sağlayıcı görselde olmayabilir. */}
                <SelectField
                  key={kind}
                  name="provider"
                  {...FIELD_TEXT.provider}
                  defaultValue={
                    filled?.provider ?? (isImage ? IMAGE_PROVIDERS[0] : (provider ?? ""))
                  }
                  error={errors.provider}
                >
                  {!isImage && <option value="">Seç</option>}
                  {(isImage ? IMAGE_PROVIDERS : PROVIDERS).map((provider) => (
                    <option key={provider} value={provider}>
                      {PROVIDER_TEXT[provider]}
                    </option>
                  ))}
                </SelectField>
              </FieldGrid>
            </Card>
            {!isImage && (
              <Card title="Sınırlar ve yetenekler">
                <TokenFields model={values ?? undefined} upper={filled} errors={errors} />
                {/* Deneme kayıtlı model ister, burada denenemez. Test durumundaki modeli kimse kullanamaz. */}
                <EffortField
                  note={
                    'Her model her seçeneği desteklemez. Ekledikten sonra, modeli açmadan önce "Dene" ile kontrol et.'
                  }
                  errors={errors}
                />
                <CapabilityFields selected={filled?.capabilities} error={errors.capabilities} />
              </Card>
            )}
            <Card title="Fiyat" note={isImage ? IMAGE_PRICE_NOTE : TOKEN_PRICE_NOTE}>
              <PriceFields errors={errors} kind={kind} current={filled?.price ?? undefined} />
              {filled?.price && (
                <PriceCheck provider={filled.provider} error={errors[PRICE_CHECKED]} />
              )}
            </Card>
          </Fragment>
        </>
      )}
    </ModelForm>
  );
}

const nameHint = (isImage: boolean) =>
  isImage ? IMAGE_FIELD_HINT.gateway_model_name : FIELD_TEXT.gateway_model_name.hint;

// Listedeki fiyat resmi değildir. Yanlış fiyat maliyeti de kullanılan krediyi de yanlış hesaplatır.
function PriceCheck({ provider, error }: { provider: Provider; error?: string }) {
  return (
    <div className="flex flex-col gap-1.5 border-t pt-4 text-sm">
      <input type="hidden" name={PRICE_FILLED} value="on" />
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          name={PRICE_CHECKED}
          aria-invalid={error ? true : undefined}
          aria-describedby={`${PRICE_CHECKED}-aciklama`}
          className="size-4 accent-primary"
        />
        Fiyatı resmi sayfayla karşılaştırdım
      </label>
      <p id={`${PRICE_CHECKED}-aciklama`} className="text-muted-foreground">
        Fiyatlar LiteLLM&apos;in listesinden geldi, listede hata olabilir.{" "}
        <a href={PRICE_PAGES[provider]} target="_blank" rel="noreferrer" className="underline">
          {PROVIDER_TEXT[provider]} fiyat sayfasını aç
        </a>
      </p>
      {error && (
        <p data-error className="text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

// isLocked: tür modelin adından belli.
type KindProps = {
  kind: NewModelKind;
  onChange: (kind: NewModelKind) => void;
  isLocked: boolean;
};

function KindField({ kind, onChange, isLocked }: KindProps) {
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
              disabled={isLocked && kind !== value}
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
