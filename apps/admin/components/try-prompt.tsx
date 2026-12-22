"use client";
// Sürümün deneme kartı. Seçilen metin modeline bu sürümün metni ve yöneticinin sorusu gider.
// Sürüm yayına girmeden denenir, kullanıcılar bu cevabı görmez.
import type { AdminModel, SystemPrompt } from "@codit/api-client";
import { type SubmitEvent, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { type Tried, tryPrompt } from "@/lib/try-model";

import { Card } from "./card";
import { FailureText } from "./failure";
import { SelectField } from "./text-field";
import { Answer } from "./try-model";

const QUESTION = "Bana Python'da bir listeyi ters çevirmeyi anlatır mısın?";

type Props = { prompt: SystemPrompt; models: AdminModel[] | null };

export function TryPrompt({ prompt, models }: Props) {
  const [attempt, setAttempt] = useState<Tried | "running" | null>(null);
  const [isMissing, setIsMissing] = useState(false);
  const isRunning = attempt === "running";

  async function send(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isRunning) return;
    const form = new FormData(event.currentTarget);
    const question = String(form.get("question") ?? "").trim();
    setIsMissing(question === "");
    if (question === "") return;
    setAttempt("running");
    setAttempt(
      await tryPrompt(
        prompt.version,
        String(form.get("model_id")),
        question,
        form.get("web_search") === "on",
      ),
    );
  }

  const note = "Gerçek modelde her deneme ücretlidir. Cevap en fazla 2.500 token, süre 20 saniye.";
  if (models === null || models.length === 0) {
    return (
      <Card title="Dene" note={note}>
        <p className="text-muted-foreground">
          {models === null
            ? "Modeller okunamadı. Sayfayı yenileyip yeniden dene."
            : "Denemek için açık ya da testte bir metin modeli yok."}
        </p>
      </Card>
    );
  }
  return (
    <Card title="Dene" note={note}>
      <form noValidate onSubmit={(event) => void send(event)} className="flex flex-col gap-4">
        <SelectField name="model_id" label="Model">
          {models.map((model) => (
            <option key={model.id} value={model.id}>
              {model.display_name}
            </option>
          ))}
        </SelectField>
        <div className="flex flex-col gap-1.5 text-sm">
          <label htmlFor="question" className="font-medium">
            Soru
          </label>
          <textarea
            id="question"
            name="question"
            rows={3}
            maxLength={2000}
            defaultValue={QUESTION}
            aria-invalid={isMissing ? true : undefined}
            aria-describedby={isMissing ? "question-hata" : undefined}
            className="rounded-md border border-input bg-background p-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
          />
          {isMissing && (
            <p id="question-hata" data-error className="text-destructive">
              Soruyu yaz.
            </p>
          )}
        </div>
        {prompt.search_text !== null && (
          <div className="flex flex-col gap-1 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" name="web_search" aria-describedby="arama-aciklama" />
              İnternette arama açık olsun
            </label>
            <p id="arama-aciklama" className="text-muted-foreground">
              Metnin sonuna arama bölümü eklenir, model gerekirse en fazla iki kez arar. Her
              aramanın ayrı ücreti var.
            </p>
          </div>
        )}
        <Button
          type="submit"
          variant="outline"
          aria-disabled={isRunning}
          className="min-w-26 self-end aria-disabled:opacity-50"
        >
          {isRunning ? "Deneniyor…" : "Dene"}
        </Button>
      </form>
      <div role="status" className="empty:hidden">
        {attempt && <Result attempt={attempt} />}
      </div>
    </Card>
  );
}

function Result({ attempt }: { attempt: Tried | "running" }) {
  if (attempt === "running") return <p>Soru modele gitti, cevabı bekleniyor.</p>;
  return (
    <>
      {attempt.ok ? <Answer {...attempt} /> : <FailureText failure={attempt} />}
      {attempt.spending && <p className="mt-2 text-muted-foreground">{attempt.spending}</p>}
    </>
  );
}
