// Sistem promptu sürümünün sayfası. Düğmeler başlığın sağında, bilgiler kartlarda durur.
import type { AdminModel, SystemPrompt } from "@codit/api-client";
import { Pencil } from "lucide-react";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import {
  budgetText,
  editHref,
  NO_IMAGE,
  NO_SEARCH,
  type PromptLimits,
  PROMPTS_HREF,
} from "@/lib/prompt-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { Field } from "./field";
import { EditEval } from "./edit-eval";
import { Panel } from "./panel";
import { VersionDiff } from "./prompt-diff";
import { PromptStatus } from "./prompt-status";
import { PublishPrompt } from "./publish-prompt";
import { TryPrompt } from "./try-prompt";

// models: denenebilecek metin modelleri. Okunamadıysa null.
type Props = {
  prompt: SystemPrompt;
  live: SystemPrompt | undefined;
  limits: PromptLimits;
  models: AdminModel[] | null;
};

export function PromptScreen({ prompt, live, limits, models }: Props) {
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
            <Link href={editHref(prompt.version)}>
              <Pencil aria-hidden />
              Düzenle
            </Link>
          </Button>
          {!prompt.is_live && <PublishPrompt prompt={prompt} live={live} maxTokens={limits.text} />}
        </>
      }
    >
      <div className="flex max-w-3xl flex-col gap-4">
        <Card title="Metin">
          <dl className="grid gap-3 sm:grid-cols-3">
            <Field name="Uzunluk">{budgetText(prompt.tokens, limits.text)}</Field>
            <Field name="Eklendi">{timeText(prompt.created_at)}</Field>
            <Field name="Son yayın">
              {prompt.last_published_at ? timeText(prompt.last_published_at) : "Hiç yayına girmedi"}
            </Field>
          </dl>
          <PromptText>{prompt.text}</PromptText>
        </Card>
        <Card title="Arama bölümü" note="Model internette arayabildiğinde metnin sonuna eklenir.">
          {prompt.search_text === null ? (
            <p className="text-muted-foreground">{NO_SEARCH}</p>
          ) : (
            <>
              <p>{budgetText(prompt.search_tokens ?? 0, limits.search)}</p>
              <PromptText>{prompt.search_text}</PromptText>
            </>
          )}
        </Card>
        <Card
          title="Görsel bölümü"
          note="Cevap yazan modele gitmez. Mesajın görsel isteyip istemediğine bakan modelin talimatıdır."
        >
          {prompt.image_text === null ? (
            <p className="text-muted-foreground">{NO_IMAGE}</p>
          ) : (
            <>
              <p>{budgetText(prompt.image_tokens ?? 0, limits.image)}</p>
              <PromptText>{prompt.image_text}</PromptText>
            </>
          )}
        </Card>
        {live && !prompt.is_live && (
          <Card title={`Yayındaki ${live.version} ile farkı`}>
            <VersionDiff before={live} after={prompt} />
          </Card>
        )}
        <TryPrompt prompt={prompt} models={models} />
        <EvalCard prompt={prompt} />
      </div>
    </Panel>
  );
}

function PromptText({ children }: { children: string }) {
  return (
    <pre className="rounded-md bg-muted p-3 font-mono leading-relaxed wrap-anywhere whitespace-pre-wrap">
      {children}
    </pre>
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
