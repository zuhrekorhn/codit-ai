// Bir kanalın denetim konuları: açık mı, hangi eşikle çalışıyor, ölçümde kaçını yakaladı.
import type { ModerationTopic } from "@codit/api-client";

import { LEVEL_TEXT, thresholdText, TOPIC_TEXT } from "@/lib/moderation-text";
import { dayText } from "@/lib/time-text";

import { Card } from "./card";
import { ModerationControls } from "./moderation-controls";
import { Badge } from "./status-badge";

type Props = { title: string; note: string; topics: ModerationTopic[] };

export function ModerationTopics({ title, note, topics }: Props) {
  const measured = topics.flatMap((topic) => topic.measured_at ?? []).sort();
  const last = measured.at(-1);
  return (
    <Card title={title} note={last ? `${note} Son ölçüm: ${dayText(last)}.` : note}>
      <ul role="list" aria-label={title} className="divide-y border-t">
        {topics.map((topic) => (
          <TopicRow key={topic.topic} topic={topic} />
        ))}
      </ul>
    </Card>
  );
}

function TopicRow({ topic }: { topic: ModerationTopic }) {
  const name = <h3 className="font-medium">{TOPIC_TEXT[topic.topic]}</h3>;
  // Bakılmayan konu veritabanında açık durabilir. Düğme çizilseydi konu korunuyor sanılırdı.
  if (!topic.is_supported) {
    return (
      <Row>
        <div>
          {name}
          <p className="text-muted-foreground">
            Denetim servisi bu kanalda bu konuya bakmıyor, bu yüzden böyle bir istek durdurulmaz.
          </p>
        </div>
        <Badge tone="warning">Bu kanalda kontrol edilemiyor</Badge>
      </Row>
    );
  }
  const isFixed = topic.level === "fixed";
  // Eşikleri aynı olan kademeler arasında seçim yapmak hiçbir şeyi değiştirmez.
  const canChooseLevel = new Set(topic.levels.map(({ threshold }) => threshold)).size > 1;
  const lockId = `${topic.channel}-${topic.topic}-kilit`;
  return (
    <Row>
      <div>
        {name}
        <Details topic={topic} showsLevel={canChooseLevel} />
        {isFixed && (
          <p id={lockId} className="text-muted-foreground">
            Bu konu kapatılamaz ve hassasiyeti seçilemez.
          </p>
        )}
        {!isFixed && !canChooseLevel && (
          <p className="text-muted-foreground">
            Bütün kademelerin eşiği aynı, bu yüzden hassasiyet seçimi yok.
          </p>
        )}
      </div>
      <ModerationControls
        topic={topic}
        canChooseLevel={canChooseLevel}
        lockedBy={isFixed ? lockId : undefined}
      />
    </Row>
  );
}

const Row = ({ children }: { children: React.ReactNode }) => (
  <li className="flex flex-col items-start justify-between gap-3 py-4 last:pb-0 sm:flex-row sm:items-center sm:gap-6">
    {children}
  </li>
);

function Details({ topic, showsLevel }: { topic: ModerationTopic; showsLevel: boolean }) {
  const chosen = topic.levels.find(({ level }) => level === topic.level);
  if (!chosen) return <p className="text-destructive">Eşiği bulunamadı, bu konuya bakılmıyor.</p>;
  const { threshold, caught, total } = chosen;
  return (
    <p className="text-muted-foreground tabular-nums">
      {showsLevel && `Hassasiyet: ${LEVEL_TEXT[topic.level]} · `}Eşik: {thresholdText(threshold)} ·{" "}
      {total > 0 ? `Yakalanan: ${caught}/${total}` : `Ölçülmedi (${topic.measured_with})`}
    </p>
  );
}
