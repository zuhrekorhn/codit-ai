"use client";

// Bir denetim konusunun aç/kapa düğmesi ve hassasiyet seçimi. İkisi de önce onay penceresi açar.
import { useRef, useState } from "react";

import type { ModerationTopic } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { LEVEL_TEXT, thresholdText, topicName } from "@/lib/moderation-text";
import {
  saveModerationTopic,
  type SelectableLevel,
  type TopicChange,
} from "@/lib/save-moderation-topic";

import { OperationDialog } from "./operation-dialog";
import { Switch } from "./switch";

// lockedBy: konu kapatılamıyorsa nedenini yazan paragrafın kimliği.
type Props = { topic: ModerationTopic; canChooseLevel: boolean; lockedBy?: string };

export function ModerationControls({ topic, canChooseLevel, lockedBy }: Props) {
  const switchRef = useRef<HTMLButtonElement>(null);
  const levelRef = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState<"switch" | "level" | null>(null);

  const name = topicName(topic.channel, topic.topic);
  const shared = {
    send: (change: TopicChange) => saveModerationTopic(topic, change),
    onClose: () => setAsking(null),
  };
  return (
    <div className="flex shrink-0 items-center gap-3">
      {canChooseLevel && (
        <Button
          ref={levelRef}
          variant="outline"
          size="sm"
          aria-label={`Hassasiyeti değiştir: ${name}`}
          onClick={() => setAsking("level")}
        >
          Hassasiyeti değiştir
        </Button>
      )}
      <Switch
        ref={switchRef}
        aria-label={name}
        aria-describedby={lockedBy}
        isOn={topic.is_enabled}
        isLocked={lockedBy !== undefined}
        onClick={() => setAsking("switch")}
      />
      {asking === "switch" && (
        <OperationDialog
          {...shared}
          title={`${name}: denetim ${topic.is_enabled ? "kapatılsın" : "açılsın"} mı?`}
          description={switchNote(topic)}
          submitText={topic.is_enabled ? "Kapat" : "Aç"}
          isDestructive={topic.is_enabled}
          read={() => ({ request: { is_enabled: !topic.is_enabled } })}
          returnFocus={() => switchRef.current}
        >
          {() => null}
        </OperationDialog>
      )}
      {asking === "level" && (
        <OperationDialog
          {...shared}
          title={`${name}: hassasiyet`}
          description="Eşik düştükçe daha çok istek engellenir. Kurgu ya da haber gibi masum metinler de takılabilir."
          submitText="Kaydet"
          read={(form) => ({ request: { level: form.get("level") as SelectableLevel } })}
          returnFocus={() => levelRef.current}
        >
          {() => <Levels topic={topic} />}
        </OperationDialog>
      )}
    </div>
  );
}

function switchNote({ is_enabled, channel, topic }: ModerationTopic) {
  if (!is_enabled) return "Açınca bu konuda eşiğe ulaşan yeni istekler durdurulur.";
  const off = "Kapatınca bu konudaki yeni istekler durdurulmadan modele gider.";
  if (topic !== "self_harm" || channel !== "text") return off;
  return `${off} ALO 183 bilgisi yalnızca durdurulan istekte çıktığı için artık gösterilmez.`;
}

function Levels({ topic }: { topic: ModerationTopic }) {
  return (
    <fieldset className="flex flex-col gap-3 text-sm">
      <legend className="sr-only">Hassasiyet</legend>
      {topic.levels.map(({ level, threshold, caught, total }) => (
        <label key={level} className="flex items-start gap-2">
          <input
            type="radio"
            name="level"
            value={level}
            defaultChecked={level === topic.level}
            className="mt-0.5 size-4 accent-primary"
          />
          <span>
            {LEVEL_TEXT[level]}
            <span className="block text-muted-foreground">
              Eşik {thresholdText(threshold)}
              {total > 0 && `, ölçümde yakalanan ${caught}/${total}`}
            </span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}
