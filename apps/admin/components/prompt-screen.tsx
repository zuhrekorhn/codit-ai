// Sistem promptu sürümünün sayfası. Düğmeler başlığın sağında, bilgiler kartlarda durur.
import type { AdminModel, SystemPrompt } from "@codit/api-client";
import { Copy } from "lucide-react";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import { budgetText, PROMPTS_HREF } from "@/lib/prompt-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { Field } from "./field";
import { EditEval } from "./edit-eval";
import { Panel } from "./panel";
import { PromptDiff } from "./prompt-diff";
import { PromptStatus } from "./prompt-status";
import { PublishPrompt } from "./publish-prompt";
import { TryPrompt } from "./try-prompt";

// models: denenebilecek metin modelleri. Okunamadıysa null.
type Props = {
  prompt: SystemPrompt;
  live: SystemPrompt | undefined;
  maxTokens: number;
  models: AdminModel[] | null;
};

export function PromptScreen({ prompt, live, maxTokens, models }: Props) {
  return (
    <Panel
      current={PROMPTS_HREF}
      back={{ href: PROMPTS_HREF, name: "Sistem promptlarına dön" }}
      title={`Sistem promptu ${prompt.version}`}
      badge={<PromptStatus prompt={prompt} />}
      description={prompt.note}
      actions={
        <>
          <Button asChild variant="outline">
            <Link href={`${PROMPTS_HREF}/yeni?kaynak=${prompt.version}`}>
              <Copy aria-hidden />
              Bundan yeni sürüm
            </Link>
          </Button>
          {!prompt.is_live && <PublishPrompt prompt={prompt} live={live} maxTokens={maxTokens} />}
        </>
      }
    >
      <div className="flex max-w-3xl flex-col gap-4">
        <Card title="Metin">
          <dl className="grid gap-3 sm:grid-cols-3">
            <Field name="Uzunluk">{budgetText(prompt.tokens, maxTokens)}</Field>
            <Field name="Eklendi">{timeText(prompt.created_at)}</Field>
            <Field name="Son yayın">
              {prompt.last_published_at ? timeText(prompt.last_published_at) : "Hiç yayına girmedi"}
            </Field>
          </dl>
          <pre className="rounded-md bg-muted p-3 font-mono leading-relaxed whitespace-pre-wrap">
            {prompt.text}
          </pre>
        </Card>
        {live && !prompt.is_live && (
          <Card title={`Yayındaki ${live.version} ile farkı`}>
            <PromptDiff before={live.text} after={prompt.text} />
          </Card>
        )}
        <TryPrompt prompt={prompt} models={models} />
        <EvalCard prompt={prompt} />
      </div>
    </Panel>
  );
}

// Sürüm bir kez yayına girince sonucu kilitlenir, o sonuçla yayında kalmış olur.
function EvalCard({ prompt }: { prompt: SystemPrompt }) {
  const isLocked = prompt.was_live;
  const note = isLocked
    ? "Sürüm yayına girdiği için sonuç artık değişmez."
    : "Yeni sürüm yayına girmeden önce soru setiyle denenir, sonucu buraya yazılır.";
  return (
    <Card
      title="Soru setinin sonucu"
      note={note}
      action={!isLocked && <EditEval prompt={prompt} />}
    >
      {prompt.eval_note ? (
        <p className="whitespace-pre-wrap">{prompt.eval_note}</p>
      ) : (
        <p className="text-muted-foreground">Henüz yazılmadı.</p>
      )}
    </Card>
  );
}
