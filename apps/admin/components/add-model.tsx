"use client";
// Kataloğa yeni model ekleme formu. Metin modeli ya da LiteLLM'den geçen OpenAI görsel modeli ekler.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Fragment, useState } from "react";

import type { KnownModel } from "@codit/api-client";

import {
  FIELD_TEXT,
  IMAGE_FIELD_HINT,
  IMAGE_PRICE_NOTE,
  KNOWN_NAME_HINT,
  PRICE_PAGES,
  SIZES_FIRST,
  TOKEN_PRICE_NOTE,
} from "@/lib/field-text";
import {
  codeOf,
  findKnown,
  isClosed,
  startingValues,
  suggestedModels,
} from "@/lib/known-model-form";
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
import type { Provider } from "@/lib/providers";
import { addModel } from "@/lib/save-model";

import { Card } from "./card";
import { KnownModelNote } from "./known-model-note";
import { ModelCombobox } from "./model-combobox";
import { CapabilityFields, EffortField, ModelForm, TokenFields } from "./model-form";
import { PriceFields } from "./price-fields";
import { SelectField, TextField } from "./text-field";

const KIND_HINT: Record<NewModelKind, string> = {
  text: "Sohbette cevap yazan model.",
  image: `Sohbette görsel çizen OpenAI modeli. ${SIZES_FIRST}`,
};

type Props = {
  // Bilinen modeller. Okunamadıysa null, form elle doldurulur.
  known: KnownModel[] | null;
  // Anahtarı girilmiş sağlayıcılar. Okunamadıysa null, o zaman hepsi seçilebilir.
  connected: Provider[] | null;
  // Sağlayıcının sayfasından gelindiyse o seçili açılır.
  provider?: NewModel["provider"];
};

export function AddModel({ known, connected, provider: from }: Props) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [chosenProvider, setProvider] = useState<string>("");
  const isConnected = (provider: Provider) => !connected || connected.includes(provider);
  const start = from && isConnected(from) ? from : "";
  const [chosenKind, setKind] = useState<NewModelKind>("text");
  // Admin yazmadıkça sabit ad modelin adından gelir.
  const [typedCode, setCode] = useState<string | null>(null);
  const found = known && findKnown(name, known);
  // Çalıştırılamayan model forma yazılmaz.
  const canFill = found?.is_supported && !isClosed(found) && isConnected(found.provider);
  const filled = canFill ? found : null;
  const kind = filled?.kind ?? chosenKind;
  const isImage = kind === "image";
  const choices = (isImage && !filled ? IMAGE_PROVIDERS : PROVIDERS).filter(isConnected);
  const provider = filled?.provider ?? (isImage ? (choices[0] ?? "") : chosenProvider || start);
  const values = filled && startingValues(filled);

  function changeProvider(next: string) {
    setProvider(next);
    // Öteki sağlayıcının modeli yazılı kalmasın.
    if (found && found.provider !== next) setName("");
  }

  function changeKind(next: NewModelKind) {
    setKind(next);
    // Görselde seçili sağlayıcı OpenAI'dır, metne dönünce yeniden bilerek seçilir.
    setProvider("");
  }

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
      cancelHref={from ? `/saglayicilar/${from}` : "/modeller"}
    >
      {(errors) => (
        <>
          <Card title="Sağlayıcı ve model">
            <SelectField
              name="provider"
              {...FIELD_TEXT.provider}
              value={provider}
              onChange={(event) => changeProvider(event.currentTarget.value)}
              error={errors.provider}
            >
              <option value="" disabled>
                Seç
              </option>
              {choices.map((name) => (
                <option key={name} value={name}>
                  {PROVIDER_TEXT[name]}
                </option>
              ))}
            </SelectField>
            {connected && (
              <p className="text-muted-foreground">
                {choices.length === 0
                  ? "Model eklemek için önce bir sağlayıcının anahtarını gir. "
                  : "Aradığın sağlayıcı listede yoksa anahtarı girilmemiştir. "}
                <Link href="/saglayicilar" className="underline">
                  Sağlayıcı ekle
                </Link>
              </p>
            )}
            <ModelCombobox
              models={suggestedModels(
                (known ?? []).filter((model) => isConnected(model.provider)),
                provider,
              )}
              label={FIELD_TEXT.gateway_model_name.label}
              hint={known ? KNOWN_NAME_HINT : nameHint(isImage)}
              value={name}
              onChange={setName}
              onLeave={() => filled && setName(filled.gateway_model_name)}
              error={errors.gateway_model_name}
            />
            {known && (
              <div role="status" className="empty:hidden">
                {found && (
                  <KnownModelNote model={found} isConnected={isConnected(found.provider)} />
                )}
              </div>
            )}
            {/* Tanınan modelin türü bellidir. Liste varken ad yazılmadan da sorulmaz. */}
            {found || (known && !name.trim()) ? (
              <input type="hidden" name="kind" value={kind} />
            ) : (
              <KindField kind={kind} onChange={changeKind} />
            )}
          </Card>
          {/* Başka bir model tanınınca öncekinin bilgileri kalmasın diye alanlar baştan kurulur. */}
          <Fragment key={filled?.gateway_model_name ?? ""}>
            <Card title="Kullanıcı nasıl görecek">
              <TextField
                name="display_name"
                {...FIELD_TEXT.display_name}
                defaultValue={values?.display_name}
                maxLength={100}
                error={errors.display_name}
              />
            </Card>
            <Card title="Fiyat" note={isImage ? IMAGE_PRICE_NOTE : TOKEN_PRICE_NOTE}>
              <PriceFields errors={errors} kind={kind} current={filled?.price ?? undefined} />
              {filled?.price && (
                <PriceCheck provider={filled.provider} error={errors[PRICE_CHECKED]} />
              )}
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
          </Fragment>
          {/* Hata içerideyse kapalı kalmaz, yoksa neyin yanlış olduğu görünmezdi. */}
          <details
            open={errors.code ? true : undefined}
            className="rounded-xl border bg-card p-5 text-sm text-card-foreground"
          >
            <summary className="cursor-pointer text-base font-semibold">Gelişmiş</summary>
            <div className="mt-4 flex flex-col">
              <TextField
                name="code"
                {...FIELD_TEXT.code}
                value={typedCode ?? codeOf(filled?.gateway_model_name ?? name)}
                onChange={(event) => setCode(event.currentTarget.value)}
                maxLength={64}
                error={errors.code}
              />
            </div>
          </details>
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
