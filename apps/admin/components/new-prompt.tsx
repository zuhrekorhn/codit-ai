"use client";
// Sistem promptunun yeni sürümünü yazma formu. Uzunluk yazarken sayılır.
import type { SystemPrompt } from "@codit/api-client";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { budgetText, promptTokens, PROMPTS_HREF } from "@/lib/prompt-text";
import { createPrompt } from "@/lib/save-prompt";
import type { NotSaved } from "@/lib/save-model";

import { Card } from "./card";
import { ModelForm } from "./model-form";
import { TextField } from "./text-field";

type Fields = { text?: string; note?: string };
type NewVersion = { text: string; note: string };
type Props = { source: SystemPrompt | undefined; maxTokens: number };

export function NewPrompt({ source, maxTokens }: Props) {
  const router = useRouter();
  const [text, setText] = useState(source?.text ?? "");
  const tokens = promptTokens(text);

  function read(form: FormData) {
    const value = {
      text: String(form.get("text") ?? ""),
      note: String(form.get("note") ?? "").trim(),
    };
    const errors: Fields = {};
    if (value.text.trim() === "") errors.text = "Metni yaz.";
    else if (promptTokens(value.text) > maxTokens)
      errors.text = "Metin token payını aşıyor, kısalt.";
    else if (source && value.text === source.text)
      errors.text = `Metin ${source.version} ile aynı.`;
    if (value.note === "") errors.note = "Neyin neden değiştiğini kısaca yaz.";
    return { value, errors };
  }

  async function save({ text, note }: NewVersion): Promise<NotSaved<Fields> | null> {
    const saved = await createPrompt(text, note);
    if (!("version" in saved)) return { failure: saved };
    router.push(`${PROMPTS_HREF}/${saved.version}`);
    router.refresh();
    return null;
  }

  return (
    <ModelForm<NewVersion, Fields>
      read={read}
      save={save}
      submit={{ text: "Kaydet", busy: "Kaydediliyor…" }}
      cancelHref={PROMPTS_HREF}
    >
      {(errors) => (
        <Card title="Metin" note={source && `${source.version} sürümünden başladı.`}>
          <PromptText
            text={text}
            onChange={setText}
            budget={budgetText(tokens, maxTokens)}
            isOver={tokens > maxTokens}
            error={errors.text}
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

type TextProps = {
  text: string;
  onChange: (text: string) => void;
  budget: string;
  isOver: boolean;
  error: string | undefined;
};

// Sayaç ekran okuyucuya her tuşta değil, yazmaya ara verince okunur (aria-live="polite").
function PromptText({ text, onChange, budget, isOver, error }: TextProps) {
  const describedBy = ["text-sayac", error && "text-hata"].filter(Boolean).join(" ");
  return (
    <div className="flex flex-col gap-1.5 text-sm">
      <label htmlFor="text" className="font-medium">
        Sistem promptu
      </label>
      <textarea
        id="text"
        name="text"
        rows={14}
        maxLength={8000}
        value={text}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className="scroll-mb-28 rounded-md border border-input bg-background p-3 font-mono leading-relaxed outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
      />
      <p
        id="text-sayac"
        aria-live="polite"
        className={isOver ? "text-destructive" : "text-muted-foreground"}
      >
        {budget}. Bu sayı servisin tahminidir, kullanılan model biraz farklı sayabilir.
      </p>
      {error && (
        <p id="text-hata" data-error className="text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
