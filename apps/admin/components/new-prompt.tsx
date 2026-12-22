"use client";
// Sistem promptunun yeni sürümünü yazma formu. Uzunluk yazarken sayılır.
import type { SystemPrompt } from "@codit/api-client";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  budgetText,
  DATE_PLACEHOLDER,
  promptTokens,
  PROMPTS_HREF,
  searchTokens,
} from "@/lib/prompt-text";
import { createPrompt } from "@/lib/save-prompt";
import type { NotSaved } from "@/lib/save-model";

import { Card } from "./card";
import { ModelForm } from "./model-form";
import { TextField } from "./text-field";

type Fields = { text?: string; search_text?: string; note?: string };
type NewVersion = { text: string; searchText: string | null; note: string };
type Props = { source: SystemPrompt | undefined; maxTokens: number; maxSearchTokens: number };

const OVER = "Metin token payını aşıyor, kısalt.";
const SEARCH_HINT = `Üç şeyi yaz: ne zaman araması gerektiğini, bugünün tarihini ve web sayfalarındaki yazıların ona talimat veremeyeceğini. ${DATE_PLACEHOLDER} yazdığın yere o günün tarihi girer. Boş bırakırsan bu sürüm yayındayken hiçbir model internette arama yapmaz.`;

export function NewPrompt({ source, maxTokens, maxSearchTokens }: Props) {
  const router = useRouter();
  const [text, setText] = useState(source?.text ?? "");
  const [searchText, setSearchText] = useState(source?.search_text ?? "");

  function read(form: FormData) {
    const value = {
      text: String(form.get("text") ?? ""),
      searchText: writtenOrNull(form.get("search_text")),
      note: String(form.get("note") ?? "").trim(),
    };
    const errors: Fields = {};
    if (value.text.trim() === "") errors.text = "Metni yaz.";
    else if (promptTokens(value.text) > maxTokens) errors.text = OVER;
    else if (source && value.text === source.text && value.searchText === source.search_text)
      errors.text = `Metin ${source.version} ile aynı.`;
    if (value.searchText !== null && searchTokens(value.searchText) > maxSearchTokens)
      errors.search_text = OVER;
    if (value.note === "") errors.note = "Neyin neden değiştiğini kısaca yaz.";
    return { value, errors };
  }

  async function save({ text, searchText, note }: NewVersion): Promise<NotSaved<Fields> | null> {
    const saved = await createPrompt(text, searchText, note);
    if (!("version" in saved)) return { failure: saved };
    router.push(`${PROMPTS_HREF}/${saved.version}`);
    router.refresh();
    return null;
  }

  return (
    <ModelForm<NewVersion, Fields>
      read={read}
      save={save}
      submit={{ text: "Yeni sürüm olarak kaydet", busy: "Kaydediliyor…" }}
      cancelHref={PROMPTS_HREF}
    >
      {(errors) => (
        <Card title="Metin" note={source && `${source.version} sürümünden başladı.`}>
          <PromptText
            name="text"
            label="Sistem promptu"
            rows={14}
            text={text}
            onChange={setText}
            tokens={promptTokens(text)}
            maxTokens={maxTokens}
            error={errors.text}
          />
          <PromptText
            name="search_text"
            label="Arama bölümü"
            hint={SEARCH_HINT}
            rows={8}
            text={searchText}
            onChange={setSearchText}
            tokens={searchText.trim() === "" ? 0 : searchTokens(searchText)}
            maxTokens={maxSearchTokens}
            error={errors.search_text}
          />
          <TextField
            name="note"
            label="Not"
            hint="Örneğin: Kod örneklerini kısa tutsun diye bir cümle ekledim."
            maxLength={500}
            error={errors.note}
          />
        </Card>
      )}
    </ModelForm>
  );
}

// Boş bölüm servise null gider, o sürümde arama yoktur.
function writtenOrNull(value: FormDataEntryValue | null) {
  const text = String(value ?? "");
  return text.trim() === "" ? null : text;
}

type TextProps = {
  name: string;
  label: string;
  hint?: string;
  rows: number;
  text: string;
  onChange: (text: string) => void;
  tokens: number;
  maxTokens: number;
  error: string | undefined;
};

// Sayaç ekran okuyucuya her tuşta değil, yazmaya ara verince okunur (aria-live="polite").
function PromptText(props: TextProps) {
  const { name, label, hint, rows, text, onChange, tokens, maxTokens, error } = props;
  const describedBy = [hint && `${name}-aciklama`, `${name}-sayac`, error && `${name}-hata`]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor={name} className="font-medium">
        {label}
      </label>
      {hint && (
        <p id={`${name}-aciklama`} className="text-muted-foreground">
          {hint}
        </p>
      )}
      <textarea
        id={name}
        name={name}
        rows={rows}
        maxLength={8000}
        value={text}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className="scroll-mb-28 rounded-md border border-input bg-background p-3 font-mono leading-relaxed outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
      />
      <p
        id={`${name}-sayac`}
        aria-live="polite"
        className={tokens > maxTokens ? "text-destructive" : "text-muted-foreground"}
      >
        {budgetText(tokens, maxTokens)}. Bu sayı servisin tahminidir, kullanılan model biraz farklı
        sayabilir.
      </p>
      {error && (
        <p id={`${name}-hata`} data-error className="text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
